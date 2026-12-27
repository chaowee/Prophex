"""周期网格：真实开盘时间的取整口径（本仓唯一来源）。

这里钉住的是一个**真缺陷**的回归。取整若写成 `epoch - epoch % interval`，就等于假设所有周期都锚在
1970-01-01——而那天是**周四**。上游的周 K 开在**周一** 00:00 UTC，台账里记的又是上游返回的真实开盘
时间，于是 1w 的判定窗口右端永远落在没有 K 线的周四上、缺口永不闭合：`covered` 恒为假，而那一格
根本不存在，补数也补不上。

取整口径只有 `coverage.grid_floor` 一份，锚点在 `TIMEFRAME_GRID_ORIGIN_MS` 里逐周期显式列出。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from _market_store_helpers import _kline

from prophex_gateway.contracts.generated import (
    TIMEFRAME_GRID_ORIGIN_MS,
    TIMEFRAME_MS,
)
from prophex_gateway.services.infra.coverage import (
    closed_boundary,
    grid_floor,
    last_closed_epoch,
)
from prophex_gateway.services.infra.time_utils import (
    datetime_to_epoch_ms,
    epoch_ms_to_iso,
    iso_to_epoch_ms,
)
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market_store.store import MarketDataStore

HOUR_MS = TIMEFRAME_MS["1h"]
DAY_MS = TIMEFRAME_MS["1d"]
WEEK_MS = TIMEFRAME_MS["1w"]

#: 2026-06-01 是**周一**。本文件的"现在"取这一刻（00:00 UTC，正好在格点上）。
MONDAY_MS = datetime_to_epoch_ms(datetime(2026, 6, 1, tzinfo=UTC))
NOW_MS = MONDAY_MS + 12 * HOUR_MS
#: 落在**一格中间**的时刻：1h 的第 7 分钟、1w 的那一周中间。只在整点上算对的写法在这里会红。
MID_CELL_MS = NOW_MS + 7 * 60 * 1000


def _weekday(epoch_ms: int) -> int:
    """周一 = 0（与 `datetime.weekday` 同口径）。"""
    return datetime.fromtimestamp(epoch_ms / 1000, tz=UTC).weekday()


class _RefusingProvider:
    """本文件的用例都不该取数：台账够不够是**读**出来的结论，不是取出来的。"""

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        raise AssertionError(f"不该联网取数：{symbol} {interval}")


def test_every_timeframe_declares_its_grid_origin() -> None:
    """新增周期必须**显式**声明锚点。

    锚点表刻意不给默认值：给一个"默认 0"就等于让"锚在 epoch"这条假设对没人看过的周期自动生效，
    而那正是本文件开头那个缺陷的成因。键集不一致时这里会红。
    """
    assert set(TIMEFRAME_GRID_ORIGIN_MS) == set(TIMEFRAME_MS)


def test_weekly_grid_lands_on_monday_utc() -> None:
    """1w 的格点必须是**周一 00:00 UTC**——epoch 是周四，这就是原点要偏 4 天的原因。"""
    assert _weekday(MONDAY_MS) == 0, "本用例的前提：2026-06-01 是周一"

    assert grid_floor(MONDAY_MS, "1w") == MONDAY_MS
    assert grid_floor(MONDAY_MS + 6 * DAY_MS, "1w") == MONDAY_MS, "周日仍属于这一格"
    assert grid_floor(MONDAY_MS + 7 * DAY_MS, "1w") == MONDAY_MS + WEEK_MS

    # 逐格扫一年：每次取整都必须落在周一零点，且整周内恒定（取整的幂等性）。
    cursor = MONDAY_MS
    for _ in range(52):
        assert _weekday(cursor) == 0, f"{epoch_ms_to_iso(cursor)} 不是周一"
        assert cursor % DAY_MS == 0, f"{epoch_ms_to_iso(cursor)} 不是零点"
        assert grid_floor(cursor, "1w") == cursor
        assert grid_floor(cursor + 3 * DAY_MS, "1w") == cursor, "周四仍应落回这一格的周一"
        cursor += WEEK_MS


@pytest.mark.parametrize("timeframe", ["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d"])
def test_epoch_aligned_timeframes_keep_the_plain_arithmetic(timeframe: str) -> None:
    """锚点确实是 epoch 的周期，取整结果必须与**逐格一致**。

    这条是"不制造无谓行为变化"的护栏：收口某一行时不该顺手改动其余本来正确的周期。

    **`3d` 不在表里**：它被当成 epoch 对齐，2026-09-25 那条 live 用例拿真实样本把它否掉了
    （现行锚是 1 天）——把它留在这里就等于把那个错的假定再钉一遍。
    """
    interval_ms = TIMEFRAME_MS[timeframe]
    for offset in (0, 1, interval_ms // 2, interval_ms - 1):
        moment = NOW_MS + 13 * HOUR_MS + offset
        assert grid_floor(moment, timeframe) == moment - (moment % interval_ms)


def test_weekly_window_is_covered_when_the_ledger_holds_a_full_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """台账里有一整串连续周线时，1w 的 `covered` 必须是真。

    **这是那个缺陷的回归用例**：右端取整一旦退回 `epoch % interval`，它会落在周四、比台账里
    最新的周一多出 3 天，`missing_bars` 立刻变 1——而"假"的后果是 research 被永久拒绝。
    """
    store = MarketDataStore(
        tmp_path, _RefusingProvider(), max_pages_per_request=2, auto_fill_limit=10_000
    )
    monkeypatch.setattr(store, "now", lambda: NOW_MS)

    bars = 12
    newest = grid_floor(NOW_MS, "1w") - WEEK_MS  # 最后一根**已收盘**的周线（当前这周还在形成）
    stamps = [newest - (bars - 1 - index) * WEEK_MS for index in range(bars)]
    assert _weekday(stamps[0]) == 0 and _weekday(stamps[-1]) == 0
    store.write_range("BTCUSDT", "1w", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])

    report = store.coverage_shortfall("BTCUSDT", "1w", bars)

    assert report.window_end == newest, "右端必须是网格上的周一，不是周四"
    assert _weekday(report.window_end) == 0
    assert report.window_start == stamps[0]
    assert report.covered is True, "一整串周线在前，不该判成缺数据"
    assert report.missing_bars == 0


def test_weekly_shortfall_reports_the_gap_when_the_ledger_is_really_short(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """反向：台账**确实**短了的时候要如实报缺口。

    没有这条，上面那条可以靠"永远返回 covered"来通过——那属于用假绿换真绿。
    """
    store = MarketDataStore(
        tmp_path, _RefusingProvider(), max_pages_per_request=2, auto_fill_limit=10_000
    )
    monkeypatch.setattr(store, "now", lambda: NOW_MS)

    bars = 12
    newest = grid_floor(NOW_MS, "1w")
    # 只写到倒数第三格：右端一格、左端一格真的缺。
    stamps = [newest - (bars - 1 - index) * WEEK_MS for index in range(bars - 2)]
    store.write_range("BTCUSDT", "1w", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])

    report = store.coverage_shortfall("BTCUSDT", "1w", bars)

    assert report.covered is False
    assert report.missing_bars == 2


def test_last_closed_epoch_steps_back_one_cell_from_whatever_cell_now_is() -> None:
    """最后一根已收盘 = **当前那一格**往前一格，与 `now` 落在格子的哪个位置无关。

    `now` 刻意取两种位置：一格中间（`MID_CELL_MS`）和格点上（`MONDAY_MS`）。只在其中一种下对的
    写法（`now - interval`、`floor(now)`）都在这里红——而后者正是本仓此前分析窗口那一支的写法，
    它把还没关盘的那一格算进"应该有"，于是 `covered` 恒假、每轮白跑一趟上游。
    1w 那一半同时钉住"这一格"是按网格算的：结果必须还是周一。
    """
    assert last_closed_epoch(MID_CELL_MS, "1h") == NOW_MS - HOUR_MS
    assert last_closed_epoch(MONDAY_MS, "1h") == MONDAY_MS - HOUR_MS
    assert last_closed_epoch(MID_CELL_MS, "1w") == MONDAY_MS - WEEK_MS
    assert _weekday(last_closed_epoch(MID_CELL_MS, "1w")) == 0, "退的那一格也要落在周一"


def test_closed_boundary_tells_the_latest_window_and_a_past_cursor_apart() -> None:
    """`ends_now` 的两支必须给出**不同**的答案：同一时刻退一格 / 不退。

    反向对照放在同一句断言里：`past` 取的是已经走完的那一格的开盘时刻，此时"这一格早已收盘"，
    再退一格就会少判一根。少了这一条，`ends_now` 可以被实现成恒退一格而用例照样全绿。
    """
    on_grid = MONDAY_MS
    assert closed_boundary("1h", on_grid + HOUR_MS // 2, ends_now=True) == on_grid - HOUR_MS
    past = on_grid - 10 * HOUR_MS
    assert closed_boundary("1h", past, ends_now=False) == past, "历史游标所在那一格不该被退掉"
    assert closed_boundary("1h", past, ends_now=True) == past - HOUR_MS


@pytest.mark.live
def test_live_grid_matches_the_real_upstream_open_times() -> None:
    """用**真实上游**的开盘时间核对整张锚点表（逐周期，一个不漏）。

    表里除 `1w`（周一）与 `3d`（1 天）外都是 epoch 对齐，而"按 epoch 切分"是上游对**固定间隔**
    周期的口径、对周 / 月却是日历锚定——所以每一行都值得对着真实样本核一次，不能靠类推。
    它已经抓到过一次：`3d` 曾被当成 epoch 对齐，实测取整后差一天（见 `coverage.py` 里那行的注释）。
    遍历 `TIMEFRAME_GRID_ORIGIN_MS` 而不是写死一串周期名：**新增一个周期就自动被它覆盖**。

    **只核最近这一批样本**：上游在 2023-08-15 前后给 `3d` 换过锚，更早那段落在另一个锚上，
    拿老样本核必然对不上——那不是回归，也别照它去改表。

    默认不跑（`-m 'not live'`），需要本机显式执行 `pnpm gateway:test:live`。
    核对不成立时**按断言里的提示改 `TIMEFRAME_GRID_ORIGIN_MS`**——全仓的周期取整都从那里取值。
    """
    client = BinanceClient()
    try:
        for timeframe in TIMEFRAME_GRID_ORIGIN_MS:
            rows = client.get_klines("BTCUSDT", interval=timeframe, limit=8)
            assert rows, f"{timeframe}: 上游没有返回数据，无法核对锚点"
            for row in rows:
                open_ms = iso_to_epoch_ms(str(row["ts"]))
                assert grid_floor(open_ms, timeframe) == open_ms, (
                    f"{timeframe} 的真实开盘时间 {epoch_ms_to_iso(open_ms)} 不在声明的网格上"
                    f"（取整得到 {epoch_ms_to_iso(grid_floor(open_ms, timeframe))}）："
                    "请核对 services/infra/coverage.py 的 TIMEFRAME_GRID_ORIGIN_MS。"
                )
    finally:
        client.shutdown()
