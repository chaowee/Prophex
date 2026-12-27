"""报告选定方案的事后确定性 K 线回放核验（`ReportOutcomeService`）测试。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Literal

from prophex_gateway.models.report_inputs import ReportInputsResponse
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ExecutionPlans,
    PlanMap,
    PlanMapTarget,
    ReportListItem,
    ReportSummary,
)
from prophex_gateway.services.chat.tool_report_outcome import read_report_outcome_tool
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.report.reference_card import build_reference_card
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService

_REPORT_TS = datetime(2026, 8, 10, 12, 0, tzinfo=UTC)
_HOUR_MS = 3_600_000


class _FakeKlineReader:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows

    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for row in self._rows:
            raw_ts = row.get("ts")
            if isinstance(raw_ts, str):
                open_ms = iso_to_epoch_ms(raw_ts)
                if start_epoch <= open_ms <= end_epoch:
                    out.append(row)
        return out


def _bar(hour_offset: int, open_p: str, high_p: str, low_p: str, close_p: str) -> dict[str, object]:
    open_ms = int((_REPORT_TS + timedelta(hours=hour_offset)).timestamp() * 1000)
    return {
        "ts": datetime.fromtimestamp(open_ms / 1000, tz=UTC).isoformat(),
        "open": open_p,
        "high": high_p,
        "low": low_p,
        "close": close_p,
        "volume": "100",
    }


def _make_report(
    *,
    direction: Literal["long", "short"] = "long",
    status: Literal["actionable", "watch_only"] = "actionable",
    entry_zone: str = "100 - 101",
    entry_price: str = "100",
    stop: str = "95",
    tp1: str = "110",
    tp2: str | None = "120",
    runner: str | None = None,
    created_at: datetime = _REPORT_TS,
) -> AnalysisReport:
    targets = [PlanMapTarget(role="tp1", price=tp1, source="range_structure")]
    if tp2 is not None:
        targets.append(PlanMapTarget(role="tp2", price=tp2, source="reference_timeframe"))
    if runner is not None:
        targets.append(PlanMapTarget(role="runner", price=runner, source="reference_timeframe"))
    plan = ExecutionPlan(
        direction=direction,
        plan_id=f"{direction}_1",
        setup="range_reversion",
        entry_zone=entry_zone,
        entry_price_hint=entry_price,
        invalidation_level=stop,
        stop_loss=stop,
        targets=[t.price for t in targets],
        selected_target=tp1,
        rr="2.0",
        grade="A" if status == "actionable" else "watch",
        status=status,
    )
    plan_map = PlanMap(
        plan_id=f"{direction}_1",
        direction=direction,
        management_timeframe="1h",
        entry_price=entry_price,
        stop_loss=stop,
        targets=targets,
    )
    return AnalysisReport(
        report_id="rpt_outcome_1",
        task_id="tsk_1",
        symbol="BTCUSDT",
        status="completed",
        created_at=created_at,
        updated_at=created_at,
        summary=ReportSummary(
            direction=direction, confidence="70%", thesis="测试报告", primary_timeframe="1h"
        ),
        execution_plans=ExecutionPlans(
            long_plan=plan if direction == "long" else None,
            short_plan=plan if direction == "short" else None,
            selected_direction=direction,
            selected_plan=plan.plan_id,
            plan_map=plan_map,
        ),
    )


def _service(
    rows: list[dict[str, object]], *, hours_elapsed: int = 10, live: str | None = None
) -> ReportOutcomeService:
    now_ms = int((_REPORT_TS + timedelta(hours=hours_elapsed)).timestamp() * 1000)
    return ReportOutcomeService(
        _FakeKlineReader(rows),
        live_price_reader=(lambda _sym: live) if live is not None else None,
        now_ms=lambda: now_ms,
    )


def test_watch_only_and_no_post_data_report_honestly() -> None:
    svc = _service([])
    watch = svc.evaluate(_make_report(status="watch_only"))
    assert watch.status == "not_applicable"
    assert watch.note_code == "watch_only_plan"

    no_data = svc.evaluate(_make_report())
    assert no_data.status == "no_post_data"
    assert no_data.bars_evaluated == 0


def test_mid_bar_report_creation_skips_contaminated_open_candle() -> None:
    # 报告在 12:20 生成：12:00 那根 K 线包含生成前 20 分钟的影线（low=90），严禁计入事后止损！
    mid_ts = _REPORT_TS + timedelta(minutes=20)
    rows = [
        _bar(0, "104", "105", "90", "103"),  # 12:00..13:00（含生成前历史）
        _bar(1, "103", "104", "102", "103"),  # 13:00..14:00（干净盘后）
    ]
    outcome = _service(rows, hours_elapsed=2).evaluate(_make_report(created_at=mid_ts))
    assert outcome.status == "awaiting_entry"
    assert outcome.bars_evaluated == 1


def test_awaiting_entered_open_tp1_and_full_target_hit_progression() -> None:
    awaiting = _service([_bar(0, "104", "106", "102", "105")], hours_elapsed=1).evaluate(
        _make_report()
    )
    assert awaiting.status == "awaiting_entry"

    entered_open = _service(
        [_bar(0, "103", "104", "100.5", "102"), _bar(1, "102", "106", "98", "104")],
        hours_elapsed=2,
        live="105",
    ).evaluate(_make_report())
    assert entered_open.status == "entered_open"
    assert entered_open.unrealized_r == "1.00"
    assert entered_open.mfe_r == "1.20"
    assert entered_open.mae_r == "-0.40"

    tp1_hit = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "112", "101", "109")],
        hours_elapsed=2,
        live="108",
    ).evaluate(_make_report())
    assert tp1_hit.status == "tp1_hit"
    assert tp1_hit.tp1_reached is True
    assert tp1_hit.realized_r == "2.00"

    full_hit = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "122", "101", "121")],
    ).evaluate(_make_report())
    assert full_hit.status == "target_hit"
    assert full_hit.realized_r == "4.00"


def test_pre_entry_invalidation_post_entry_stop_and_missed_entry() -> None:
    # 未触及 100..101（假定空头入场 100..101 止损 105，价格从 98 不进 100 直接无成交？不对：多头从 97 直接跌破 95）
    pre_inv = _service([_bar(0, "98", "99", "94", "94.5")]).evaluate(_make_report())
    assert pre_inv.status == "invalidated"
    assert pre_inv.invalidation_before_entry is True
    assert pre_inv.realized_r is None
    assert pre_inv.note_code == "pre_entry_invalidation"

    post_stop = _service(
        [_bar(0, "103", "104", "100", "101"), _bar(1, "101", "102", "94", "95")]
    ).evaluate(_make_report())
    assert post_stop.status == "invalidated"
    assert post_stop.invalidation_before_entry is False
    assert post_stop.realized_r == "-1.00"

    missed = _service([_bar(0, "104", "111", "103", "110")]).evaluate(_make_report())
    assert missed.status == "missed"
    assert missed.note_code == "missed_entry_to_tp1"


def test_ambiguous_intrabar_cases_never_fabricate_order() -> None:
    # 1. 入场后同一根 K 线同时打穿止损 95 与第一目标 110
    stop_and_tp = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "111", "94", "102")]
    ).evaluate(_make_report())
    assert stop_and_tp.status == "ambiguous_intrabar"
    assert stop_and_tp.note_code == "intrabar_stop_and_target"

    # 2. 未入场时开盘在 105（入场区与 TP1 之间），同根既下探 100 又上摸 111
    entry_and_tp = _service([_bar(0, "105", "111", "100", "108")]).evaluate(_make_report())
    assert entry_and_tp.status == "ambiguous_intrabar"
    assert entry_and_tp.note_code == "intrabar_entry_and_target"

    # 3. 未入场时开盘在 98（止损 95 与入场 100 之间），同根既上触 100.5 又下破 94
    entry_and_stop = _service([_bar(0, "98", "100.5", "94", "97")]).evaluate(_make_report())
    assert entry_and_stop.status == "ambiguous_intrabar"
    assert entry_and_stop.note_code == "intrabar_entry_and_stop"


def test_reference_card_and_chat_tool_expose_prior_plan_outcome() -> None:
    report = _make_report()
    svc = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "112", "101", "109")],
        hours_elapsed=2,
    )
    outcome = svc.evaluate(report)
    card = build_reference_card(report, plan_outcome=outcome)

    assert card.prior_plan_outcome is not None
    assert card.prior_plan_outcome.status == "tp1_hit"
    assert card.prior_plan_outcome.realized_r == "2.00"
    assert "current_price" not in json.dumps(card.model_dump(mode="json"))

    class _FakeReportService:
        def get(self, report_id: str) -> AnalysisReport:
            if report_id == report.report_id:
                return report
            raise KeyError(report_id)

        def get_inputs(self, report_id: str) -> ReportInputsResponse:
            raise NotImplementedError

        def list(
            self,
            *,
            limit: int = 20,
            offset: int = 0,
            symbol: str | None = None,
        ) -> tuple[list[ReportListItem], int]:
            return [], 0

    ok_tool = read_report_outcome_tool(
        {"report_id": report.report_id},
        report_service=_FakeReportService(),
        report_outcome_service=svc,
    )
    assert ok_tool.is_error is False
    parsed = json.loads(ok_tool.content)
    assert parsed["status"] == "tp1_hit"

    missing_tool = read_report_outcome_tool(
        {"report_id": "rpt_missing"},
        report_service=_FakeReportService(),
        report_outcome_service=svc,
    )
    assert missing_tool.is_error is True
    assert json.loads(missing_tool.content)["code"] == "report_not_found"


def test_kline_gap_stops_replay_honestly_unless_already_resolved() -> None:
    # 1. 首根盘后 K 线缺失（直接跳到 +3h）：不跨洞猜测，诚实返回 data_gap
    initial_gap = _service([_bar(3, "101", "112", "100", "111")], live="115").evaluate(
        _make_report()
    )
    assert initial_gap.status == "data_gap"
    assert initial_gap.bars_evaluated == 0
    assert initial_gap.evaluated_through is None
    assert initial_gap.unrealized_r is None
    assert initial_gap.note_code == "post_report_kline_gap"

    # 2. 第 0 根入场但尚未终局，第 1..3 根缺失，第 4 根止盈：停在缺口前报 data_gap
    mid_gap = _service(
        [_bar(0, "103", "104", "100.5", "102"), _bar(4, "102", "122", "101", "121")],
        live="121",
    ).evaluate(_make_report())
    assert mid_gap.status == "data_gap"
    assert mid_gap.bars_evaluated == 1
    assert mid_gap.unrealized_r is None
    assert mid_gap.note_code == "post_report_kline_gap"

    # 3. 缺口发生前已在连续前序根达成终局（第 1 根直达终极目标），后续第 5 根缺口不影响终局结论
    resolved_before_gap = _service(
        [
            _bar(0, "102", "103", "100", "101"),
            _bar(1, "101", "122", "101", "121"),
            _bar(5, "90", "92", "88", "89"),
        ]
    ).evaluate(_make_report())
    assert resolved_before_gap.status == "target_hit"
    assert resolved_before_gap.realized_r == "4.00"
    assert resolved_before_gap.bars_evaluated == 2

    # 4. 尾部缺口：第 0..1 根入场后尚未终局，但本地缺少 +2h..+9h 的最新已收盘 K 线，严禁跨洞用现价算收益
    trailing_gap = _service(
        [_bar(0, "103", "104", "100.5", "102"), _bar(1, "102", "106", "98", "104")],
        hours_elapsed=10,
        live="118",
    ).evaluate(_make_report())
    assert trailing_gap.status == "data_gap"
    assert trailing_gap.unrealized_r is None
    assert trailing_gap.note_code == "post_report_kline_gap"


def test_entered_open_clamps_mfe_and_mae_to_live_unrealized_r() -> None:
    # 已收盘最高 104 (+0.80R)、最低 99 (-0.20R)，盘中实时价冲至 108 (+1.60R) 时 MFE 不得小于浮动赔率
    bull_surge = _service(
        [_bar(0, "103", "104", "100.5", "102"), _bar(1, "102", "103", "99", "102")],
        hours_elapsed=2,
        live="108",
    ).evaluate(_make_report())
    assert bull_surge.status == "entered_open"
    assert bull_surge.unrealized_r == "1.60"
    assert bull_surge.mfe_r == "1.60"
    assert bull_surge.mae_r == "-0.20"


def test_session_taker_flow_covers_all_24_utc_hours_without_dropping_late_us() -> None:
    from prophex_gateway.models.technical import MarketSnapshotCandle
    from prophex_gateway.services.deterministic.price_volume import session_taker_flow_reading

    origin = datetime(2026, 8, 10, 0, 0, tzinfo=UTC)
    candles = [
        MarketSnapshotCandle(
            ts=origin + timedelta(hours=h),
            open="100",
            high="102",
            low="99",
            close="101",
            volume="1000",
            taker_buy_base_volume="620",
        )
        for h in range(24)
    ]
    reading = session_taker_flow_reading(candles, "1h")
    assert reading is not None
    assert reading["late_us_21_24"]["bars"] == 3
    total_bucketed = sum(
        reading[key]["bars"] for key in ("asia_00_08", "europe_08_13", "us_13_21", "late_us_21_24")
    )
    assert total_bucketed == reading["window_bars"] == 24
    assert session_taker_flow_reading(candles, "5m") is None


def test_skipped_leading_candle_tracks_true_last_evaluated_bar() -> None:
    # 报告落库时刻为 12:15（落在 12:00 K 线内），expected_open_ms 为 13:00。
    # 若 12:15 存在一条早于 13:00 的异常偏移行（>= start_ms 但 < expected_open_ms），会被跳过；
    # evaluated_through 与 latest_price 必须取实际评估到的末根（14:00），绝不取错位索引。
    report = _make_report(created_at=_REPORT_TS + timedelta(minutes=15))
    skewed_row: dict[str, object] = {
        "ts": (_REPORT_TS + timedelta(minutes=20)).isoformat(),
        "open": "102",
        "high": "103",
        "low": "101.5",
        "close": "102.5",
        "volume": "100",
    }
    bars: list[dict[str, object]] = [
        skewed_row,
        _bar(1, "102", "103", "100.5", "101"),
        _bar(2, "101", "104", "100.8", "103.5"),
    ]
    outcome = _service(bars, hours_elapsed=3).evaluate(report)
    assert outcome.bars_evaluated == 2
    assert outcome.evaluated_through == _REPORT_TS + timedelta(hours=3)
    assert outcome.latest_price == "103.5"


def test_blended_realized_r_computes_partial_tp_weights_without_overwriting_primary_metrics() -> (
    None
):
    # 1. 2 目标（entry=100, stop=95 => 1R=5; tp1=105=+1R, tp2=115=+3R）：50%/50%
    # 到达 TP1 后回撤打损：主口径仍为 tp1_hit / realized_r=+1.00，并行分批参考为 0.5*1 + 0.5*(-1) = 0.00
    rep_2 = _make_report(tp1="105", tp2="115")
    stopped_after_tp1 = _service(
        [
            _bar(0, "102", "103", "100", "101"),
            _bar(1, "101", "106", "101", "104"),
            _bar(2, "104", "104.5", "94", "94.5"),
        ]
    ).evaluate(rep_2)
    assert stopped_after_tp1.status == "tp1_hit"
    assert stopped_after_tp1.realized_r == "1.00"
    assert stopped_after_tp1.blended_split_weights == [50, 50]
    assert stopped_after_tp1.blended_realized_r == "0.00"

    # 全额达成 TP2：主口径 +3.00，并行分批参考 0.5*1 + 0.5*3 = +2.00
    full_2 = _service(
        [
            _bar(0, "102", "103", "100", "101"),
            _bar(1, "101", "116", "101", "115.5"),
        ]
    ).evaluate(rep_2)
    assert full_2.status == "target_hit"
    assert full_2.realized_r == "3.00"
    assert full_2.blended_realized_r == "2.00"

    # 2. 3 目标（tp1=+1R, tp2=+2R, runner=+4R）：40%/30%/30%
    # 达 TP1+TP2 后回撤打损：0.4*1 + 0.3*2 + 0.3*(-1) = +0.70
    rep_3 = _make_report(tp1="105", tp2="110", runner="120")
    stopped_after_tp2 = _service(
        [
            _bar(0, "102", "103", "100", "101"),
            _bar(1, "101", "111", "101", "110"),
            _bar(2, "110", "111", "94", "95"),
        ]
    ).evaluate(rep_3)
    assert stopped_after_tp2.status == "tp2_hit"
    assert stopped_after_tp2.realized_r == "2.00"
    assert stopped_after_tp2.blended_split_weights == [40, 30, 30]
    assert stopped_after_tp2.blended_realized_r == "0.70"

    # 3. 单目标方案不编造分批参考
    single_tp = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "112", "101", "111")],
        hours_elapsed=2,
    ).evaluate(_make_report(tp1="110", tp2=None))
    assert single_tp.blended_realized_r is None
    assert single_tp.blended_split_weights is None


def test_outcome_cache_fingerprint_live_isolation_and_monotonic_targets() -> None:
    from collections.abc import Sequence

    class _MemCache:
        def __init__(self) -> None:
            self.rows: dict[tuple[str, str, str], str] = {}

        def get_report_plan_outcomes(
            self, report_ids: Sequence[str]
        ) -> dict[tuple[str, str, str], str]:
            return {k: v for k, v in self.rows.items() if k[0] in set(report_ids)}

        def upsert_report_plan_outcomes(self, entries: Sequence[tuple[str, str, str, str]]) -> None:
            for rpt_id, plan_id, tf, payload in entries:
                self.rows[(rpt_id, plan_id, tf)] = payload

    cache = _MemCache()
    bars = [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "122", "101", "121")]
    now_ms = int((_REPORT_TS + timedelta(hours=10)).timestamp() * 1000)

    # 1. 首次带瞬态实时价 150 写入终态缓存：返回体带 150，但落盘缓存必须记收盘价 121
    svc_live = ReportOutcomeService(
        _FakeKlineReader(bars),
        live_price_reader=lambda _sym: "150",
        now_ms=lambda: now_ms,
        outcome_cache=cache,
    )
    first = svc_live.evaluate(_make_report())
    assert first.status == "target_hit"
    assert first.latest_price == "150"

    # 2. 离线复用缓存（无 live_price_reader）：latest_price 为 121 而非旧实时价 150
    svc_offline = ReportOutcomeService(
        _FakeKlineReader([]),
        live_price_reader=None,
        now_ms=lambda: now_ms,
        outcome_cache=cache,
    )
    hydrated = svc_offline.evaluate(_make_report())
    assert hydrated.status == "target_hit"
    assert hydrated.latest_price == "121"

    # 3. 方案止盈/止损改动后指纹失配，不命中旧缓存
    changed = svc_offline.evaluate(_make_report(tp2="130"))
    assert changed.status == "no_post_data"

    # 4. 乱序目标（tp1=120, tp2=110）自动按盈利方向归一化排序，终态 blended_r 不受 live_price 污染
    reordered = _service(
        [_bar(0, "102", "103", "100", "101"), _bar(1, "101", "122", "101", "121")],
        live="999",
    ).evaluate(_make_report(tp1="120", tp2="110"))
    assert reordered.status == "target_hit"
    assert reordered.tp1_price == "110"
    assert reordered.tp2_price == "120"
    assert reordered.blended_realized_r == "3.00"


def test_intrabar_stop_after_partial_tp_settles_at_reached_tp1() -> None:
    outcome = _service(
        [
            _bar(0, "102", "103", "100", "101"),
            _bar(1, "101", "112", "101", "111"),
            _bar(2, "111", "121", "94", "95"),
        ]
    ).evaluate(_make_report())
    assert outcome.status == "tp1_hit"
    assert outcome.realized_r == "2.00"
    assert outcome.note_code == "intrabar_stop_after_partial_tp"
    assert outcome.resolved_at == _REPORT_TS + timedelta(hours=1)
    assert outcome.bars_evaluated == 3
    assert outcome.blended_realized_r is None
