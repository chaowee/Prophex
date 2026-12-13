"""一次性覆盖对账：把台账缓存重算成与实际 K 线一致。

台账是缓存，K 线是事实。正常写入已经保证"不改 K 线就不改台账"；本模块只处理**存量**
偏差（历史 bug、手工恢复、迁移中断留下的过宽/过窄跨度）。它只改 `coverage` 的
`covered_from/covered_to/holes`，保留 `earliest_known_epoch` 与 `upstream_empty` 事实，
不碰任何 K 线。

默认 dry-run：用只读连接读 K 线与台账，只打印差异；`--apply` 才写。网关持有
`gateway.lock` 时拒绝运行——必须停服后再跑。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.observed_coverage import coverage_from_opens
from prophex_gateway.services.market_store.storage_tables import MarketStoreDatabase


@dataclass(frozen=True)
class CoverageReconcileResult:
    """一个 `(symbol, timeframe)` 的对账结果；`changed` 表示台账与 K 线不一致。"""

    symbol: str
    timeframe: str
    before_from: int | None
    before_to: int | None
    before_holes: int
    after_from: int | None
    after_to: int | None
    after_holes: int
    changed: bool
    applied: bool


def _open_readonly_reconcile(db_path: Path) -> sqlite3.Connection:
    uri_base = f"file:{quote(db_path.resolve().as_posix(), safe='/:')}?mode=ro"
    try:
        connection = sqlite3.connect(uri_base, uri=True)
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return connection
    except sqlite3.OperationalError:
        if "connection" in locals():
            connection.close()
        # 崩溃残留孤立 WAL（缺 -shm）时只读 dry-run 不触碰磁盘，回退 immutable=1 只读主库。
        fallback = sqlite3.connect(f"{uri_base}&immutable=1", uri=True)
        fallback.execute("PRAGMA busy_timeout = 5000")
        return fallback


def _read_candle_opens_readonly(db_path: Path, timeframe: str) -> list[int]:
    connection = _open_readonly_reconcile(db_path)
    try:
        rows = connection.execute(
            "SELECT ts FROM candles WHERE timeframe = ? ORDER BY ts", (timeframe,)
        ).fetchall()
    finally:
        connection.close()
    return [int(row[0]) for row in rows]


def _read_coverage_readonly(
    db_path: Path, timeframe: str
) -> tuple[int | None, int | None, tuple[tuple[int, int], ...]] | None:
    connection = _open_readonly_reconcile(db_path)
    try:
        row = connection.execute(
            "SELECT covered_from, covered_to, holes FROM coverage WHERE timeframe = ?",
            (timeframe,),
        ).fetchone()
    finally:
        connection.close()
    if row is None:
        return None
    raw_holes: object = json.loads(str(row[2]))
    holes: list[tuple[int, int]] = []
    if isinstance(raw_holes, list):
        for item in raw_holes:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                holes.append((int(item[0]), int(item[1])))
    return (
        None if row[0] is None else int(row[0]),
        None if row[1] is None else int(row[1]),
        tuple(sorted(holes)),
    )


def reconcile_market_coverage(state_dir: Path, *, apply: bool) -> list[CoverageReconcileResult]:
    """对账全部行情库；`apply=False` 只读不写，退出前始终释放连接池。"""
    database = MarketStoreDatabase(Path(state_dir) / "market-data")
    facts = CoverageFacts(database)
    results: list[CoverageReconcileResult] = []
    try:
        for symbol in database.store_symbols():
            db_path = database.file_for(symbol)
            if not db_path.is_file():
                continue
            for timeframe in TIMEFRAME_MS:
                opens = _read_candle_opens_readonly(db_path, timeframe)
                after_from, after_to, after_holes = coverage_from_opens(opens, timeframe)
                before = _read_coverage_readonly(db_path, timeframe)
                before_from, before_to, before_holes = (
                    (None, None, ()) if before is None else before
                )
                changed = (before_from, before_to, before_holes) != (
                    after_from,
                    after_to,
                    after_holes,
                )
                applied = False
                if changed and apply:
                    facts.replace_coverage_spans(
                        symbol,
                        timeframe,
                        after_from,
                        after_to,
                        after_holes,
                        utc_now_iso(),
                    )
                    applied = True
                results.append(
                    CoverageReconcileResult(
                        symbol=symbol,
                        timeframe=timeframe,
                        before_from=before_from,
                        before_to=before_to,
                        before_holes=len(before_holes),
                        after_from=after_from,
                        after_to=after_to,
                        after_holes=len(after_holes),
                        changed=changed,
                        applied=applied,
                    )
                )
        return results
    finally:
        database.close_all()


def _format_result(result: CoverageReconcileResult) -> str:
    marker = "APPLY" if result.applied else ("DIFF" if result.changed else "ok")
    return (
        f"{marker:5} {result.symbol:10} {result.timeframe:4}"
        f" before=({result.before_from},{result.before_to},{result.before_holes} holes)"
        f" after=({result.after_from},{result.after_to},{result.after_holes} holes)"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile market-store coverage cache against actual candles."
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(".runtime/local-state"),
        help="Prophex local state directory (default: .runtime/local-state)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the reconciled coverage spans; default is a read-only dry run",
    )
    args = parser.parse_args(argv)
    state_dir = args.state_dir.resolve()
    lock_path = state_dir / "gateway.lock"
    if lock_path.exists():
        print(f"Gateway is running ({lock_path}); quit Prophex or stop the gateway first.")
        return 2
    if args.apply:
        print(
            "Writing coverage spans. Ensure you copied .runtime/local-state to an external backup."
        )
    results = reconcile_market_coverage(state_dir, apply=args.apply)
    for result in results:
        print(_format_result(result))
    changed = sum(1 for result in results if result.changed)
    applied = sum(1 for result in results if result.applied)
    print(f"checked={len(results)} changed={changed} applied={applied}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
