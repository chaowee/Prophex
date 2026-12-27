"""覆盖台账的读/写事实：K 线表之外的那半本账。

`MarketStoreDatabase` 只管连接、锁与 K 线表；这里只管 `coverage` 与
`coverage_upstream_empty` 两张账表。它仍走同一个数据库对象（同一份连接池/按标的锁），
所以"写 K 线"与"记账"仍在同一个标的上串行。

台账是缓存：只有 `write_range` 会改跨度/洞；上游空段是另一条事实，单独记录，绝不销本地洞。
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import AbstractContextManager
from typing import Protocol

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.services.infra.coverage import (
    merge_spans,
    subtract_written_span,
)

#: 覆盖台账的 upsert。`earliest_known_epoch` 刻意不在列里：写跨度不许冒充上游边界。
UPSERT_COVERAGE_SQL = """
INSERT INTO coverage (timeframe, covered_from, covered_to, holes, updated_at)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(timeframe) DO UPDATE SET
  covered_from = excluded.covered_from,
  covered_to = excluded.covered_to,
  holes = excluded.holes,
  updated_at = excluded.updated_at
"""

_RECORD_EARLIEST_KNOWN_SQL = """
INSERT INTO coverage (timeframe, earliest_known_epoch, updated_at)
VALUES (?, ?, ?)
ON CONFLICT(timeframe) DO UPDATE SET
  earliest_known_epoch = CASE
    WHEN coverage.earliest_known_epoch IS NULL
      OR excluded.earliest_known_epoch < coverage.earliest_known_epoch
    THEN excluded.earliest_known_epoch
    ELSE coverage.earliest_known_epoch
  END,
  updated_at = excluded.updated_at
"""


class CoverageDatabase(Protocol):
    """`CoverageFacts` 需要的最小连接契约（由 `MarketStoreDatabase` 满足）。"""

    def read_session(self, symbol: str) -> AbstractContextManager[sqlite3.Connection | None]: ...

    def write_session(self, symbol: str) -> AbstractContextManager[sqlite3.Connection]: ...


class CoverageFacts:
    """覆盖台账 + 上游空段事实的读写。"""

    def __init__(self, database: CoverageDatabase) -> None:
        self._database = database

    def read_coverage(self, symbol: str, timeframe: str) -> CoverageRecord | None:
        """读覆盖台账；从没写过时返回 `None`——"没有结论"，不是"覆盖为零"。"""
        with self._database.read_session(symbol) as opened:
            if opened is None:
                return None
            row = opened.execute(
                "SELECT covered_from, covered_to, holes, earliest_known_epoch, updated_at"
                " FROM coverage WHERE timeframe = ?",
                (timeframe,),
            ).fetchone()
            empty_rows = opened.execute(
                "SELECT start_epoch, end_epoch FROM coverage_upstream_empty"
                " WHERE timeframe = ? ORDER BY start_epoch",
                (timeframe,),
            ).fetchall()
        if row is None:
            return None
        return _row_to_coverage(
            timeframe, row, merge_spans(_rows_to_spans(empty_rows), TIMEFRAME_MS[timeframe])
        )

    def read_all_coverage(self, symbol: str) -> dict[str, CoverageRecord]:
        """单次只读会话加载该交易对全部周期的覆盖台账。"""
        with self._database.read_session(symbol) as opened:
            if opened is None:
                return {}
            rows = opened.execute(
                "SELECT timeframe, covered_from, covered_to, holes, earliest_known_epoch, updated_at"
                " FROM coverage"
            ).fetchall()
            empty_rows = opened.execute(
                "SELECT timeframe, start_epoch, end_epoch"
                " FROM coverage_upstream_empty ORDER BY timeframe, start_epoch"
            ).fetchall()
        empty_by_timeframe: dict[str, list[tuple[int, int]]] = {}
        for empty_row in empty_rows:
            empty_by_timeframe.setdefault(str(empty_row["timeframe"]), []).append(
                (int(empty_row["start_epoch"]), int(empty_row["end_epoch"]))
            )
        result: dict[str, CoverageRecord] = {}
        for row in rows:
            timeframe = str(row["timeframe"])
            interval_ms = TIMEFRAME_MS.get(timeframe)
            if interval_ms is None:
                logging.getLogger(__name__).warning(
                    "Skipping coverage row with unknown timeframe %r for %s", timeframe, symbol
                )
                continue
            result[timeframe] = _row_to_coverage(
                timeframe,
                row,
                merge_spans(empty_by_timeframe.get(timeframe, []), interval_ms),
            )
        return result

    def record_earliest_known(
        self, symbol: str, timeframe: str, epoch_ms: int, updated_at: str
    ) -> None:
        """记下"这个周期在上游最早能取到哪一根"（只增不减）。"""
        with self._database.write_session(symbol) as connection:
            connection.execute(_RECORD_EARLIEST_KNOWN_SQL, (timeframe, epoch_ms, updated_at))
            connection.commit()

    def record_upstream_empty(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> bool:
        """记录一段**上游已核实为空**的区间；返回是否真的记下。

        不改变本地覆盖跨度，也不销本地洞。写入前在同一标的锁内确认该区间没有 K 线——
        若数据已经先到，空段观察就是过期事实，直接跳过。
        """
        if end_epoch < start_epoch:
            return False
        interval_ms = TIMEFRAME_MS[timeframe]
        with self._database.write_session(symbol) as connection:
            has_candle = connection.execute(
                "SELECT 1 FROM candles WHERE timeframe = ? AND ts BETWEEN ? AND ? LIMIT 1",
                (timeframe, start_epoch, end_epoch),
            ).fetchone()
            if has_candle is not None:
                return False
            rows = connection.execute(
                "SELECT start_epoch, end_epoch FROM coverage_upstream_empty WHERE timeframe = ?",
                (timeframe,),
            ).fetchall()
            spans = merge_spans([*_rows_to_spans(rows), (start_epoch, end_epoch)], interval_ms)
            connection.execute(
                "DELETE FROM coverage_upstream_empty WHERE timeframe = ?", (timeframe,)
            )
            connection.executemany(
                "INSERT INTO coverage_upstream_empty (timeframe, start_epoch, end_epoch)"
                " VALUES (?, ?, ?)",
                [(timeframe, span_start, span_end) for span_start, span_end in spans],
            )
            connection.commit()
        return True

    def trim_upstream_empty_in_conn(
        self,
        connection: sqlite3.Connection,
        timeframe: str,
        spans: list[tuple[int, int]] | tuple[tuple[int, int], ...],
    ) -> None:
        """在调用方已持有的写事务内收缩与新写入区间重叠的上游空段观察。"""
        if not spans:
            return
        interval_ms = TIMEFRAME_MS[timeframe]
        rows = connection.execute(
            "SELECT start_epoch, end_epoch FROM coverage_upstream_empty"
            " WHERE timeframe = ? ORDER BY start_epoch",
            (timeframe,),
        ).fetchall()
        if not rows:
            return
        existing = tuple(_rows_to_spans(rows))
        remaining = existing
        for start_epoch, end_epoch in spans:
            remaining = subtract_written_span(remaining, start_epoch, end_epoch, interval_ms)
        if remaining == tuple(sorted(existing)):
            return
        connection.execute("DELETE FROM coverage_upstream_empty WHERE timeframe = ?", (timeframe,))
        connection.executemany(
            "INSERT INTO coverage_upstream_empty (timeframe, start_epoch, end_epoch)"
            " VALUES (?, ?, ?)",
            [(timeframe, span_start, span_end) for span_start, span_end in remaining],
        )

    def trim_upstream_empty(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> None:
        """K 线写入后失效/收缩重叠的空段观察：事实已经被新数据推翻。"""
        with self._database.write_session(symbol) as connection:
            self.trim_upstream_empty_in_conn(connection, timeframe, [(start_epoch, end_epoch)])
            connection.commit()

    def replace_coverage_spans(
        self,
        symbol: str,
        timeframe: str,
        covered_from: int | None,
        covered_to: int | None,
        holes: tuple[tuple[int, int], ...],
        updated_at: str,
    ) -> None:
        """用实际 K 线反推的跨度**替换**台账（一次性对账专用）。

        与 `upsert_coverage` 的区别只在这里：允许跨度收缩、允许洞被重新加上。数据是事实，
        台账只是缓存。`earliest_known_epoch` 不在更新列里，保持原值。
        """
        with self._database.write_session(symbol) as connection:
            connection.execute(
                UPSERT_COVERAGE_SQL,
                (
                    timeframe,
                    covered_from,
                    covered_to,
                    json.dumps([list(hole) for hole in sorted(holes)]),
                    updated_at,
                ),
            )
            connection.commit()

    def read_candle_opens(self, symbol: str, timeframe: str) -> list[int]:
        """该周期全部 K 线的开盘时间（升序）；一次性对账用，不在图表热路径上。"""
        with self._database.read_session(symbol) as opened:
            if opened is None:
                return []
            rows = opened.execute(
                "SELECT ts FROM candles WHERE timeframe = ? ORDER BY ts", (timeframe,)
            ).fetchall()
        return [int(row["ts"]) for row in rows]


def _row_to_coverage(
    timeframe: str, row: sqlite3.Row, empty_spans: tuple[tuple[int, int], ...]
) -> CoverageRecord:
    raw_holes: object = json.loads(str(row["holes"]))
    holes: list[tuple[int, int]] = []
    if isinstance(raw_holes, list):
        for item in raw_holes:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                holes.append((int(item[0]), int(item[1])))
    covered_from = row["covered_from"]
    covered_to = row["covered_to"]
    earliest_known = row["earliest_known_epoch"]
    return CoverageRecord(
        timeframe=timeframe,
        covered_from=None if covered_from is None else int(covered_from),
        covered_to=None if covered_to is None else int(covered_to),
        holes=tuple(sorted(holes)),
        earliest_known_epoch=None if earliest_known is None else int(earliest_known),
        updated_at=str(row["updated_at"]),
        empty_spans=empty_spans,
    )


def _rows_to_spans(rows: list[sqlite3.Row]) -> list[tuple[int, int]]:
    return [(int(row["start_epoch"]), int(row["end_epoch"])) for row in rows]
