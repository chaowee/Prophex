"""确定性研究事实算子（筹码真空带/分时段主动流/历史基率/内存选美/报告复盘）单测。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ExecutionPlans,
    ReportSummary,
    StructuredLevels,
)
from prophex_gateway.models.research import ReportUserDecision
from prophex_gateway.services.market.binance_client import BinanceClientError
from prophex_gateway.services.research_facts.historical_analogs import scan_historical_analogs
from prophex_gateway.services.research_facts.market_breadth import MarketBreadthScanner
from prophex_gateway.services.research_facts.report_review import (
    aggregate_report_outcomes,
    build_report_to_now_diff,
)
from prophex_gateway.services.research_facts.session_flow import compute_session_flow
from prophex_gateway.services.research_facts.volume_profile import compute_volume_profile


def test_volume_profile_detects_poc_value_area_and_interior_lvn() -> None:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    candles: list[dict[str, object]] = []
    # 双峰筹码：60000 附近密集、70000 附近密集，中间 64500-66000 为成交真空带（LVN）
    for i in range(60):
        px = 60200.0 if i < 28 else (70000.0 if i < 56 else 65200.0)
        vol = 500.0 if i < 56 else 5.0
        ts = (t0 + timedelta(days=i)).isoformat()
        candles.append(
            {
                "ts": ts,
                "open": f"{px}",
                "high": f"{px + 300}",
                "low": f"{px - 300}",
                "close": f"{px}",
                "volume": f"{vol}",
                "quote_volume": f"{vol * px}",
            }
        )
    vp = compute_volume_profile(
        candles,
        symbol="BTCUSDT",
        timeframe="1d",
        lookback_days=60,
        bucket_count=24,
        current_price=65200.0,
    )
    assert vp.status == "ok"
    assert vp.poc_price is not None
    assert vp.vah_price is not None and vp.val_price is not None
    assert len(vp.lvn_bands) >= 1
    assert vp.current_in_lvn is True


def test_session_flow_splits_utc_windows_and_detects_dominant_session() -> None:
    t0 = datetime(2026, 5, 1, 0, 0, tzinfo=UTC)
    candles: list[dict[str, object]] = []
    for h in range(48):
        dt = t0 + timedelta(hours=h)
        hour = dt.hour
        # 美盘 13-21 UTC 持续强买，亚盘 00-08 UTC 基本平衡
        vol = 100.0
        buy_base = 85.0 if 13 <= hour < 21 else 50.0
        candles.append(
            {
                "ts": dt.isoformat(),
                "close": "65000",
                "volume": f"{vol}",
                "quote_volume": f"{vol * 65000}",
                "taker_buy_base_volume": f"{buy_base}",
                "taker_buy_quote_volume": f"{buy_base * 65000}",
            }
        )
    sf = compute_session_flow(candles, symbol="BTCUSDT", timeframe="1h", lookback_days=2)
    assert sf.status == "ok"
    assert sf.taker_coverage_pct == 100.0
    assert sf.dominant_session == "美盘"
    assert sf.dominant_side == "buy"


def test_historical_analogs_honest_gates_and_failed_sample_dates() -> None:
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    short_rows = [
        {
            "ts": (t0 + timedelta(days=i)).isoformat(),
            "open": "100",
            "high": "101",
            "low": "99",
            "close": "100",
            "volume": "10",
        }
        for i in range(180)
    ]
    res_short = scan_historical_analogs(short_rows, symbol="BTCUSDT")
    assert res_short.status == "insufficient_history"
    assert res_short.history_days_covered == 180

    # 构造 700 天历史，包含 6 次深回撤事件（其中至少 1 次 90D 收益为负 -> failed_sample_dates 非空）
    base_day = datetime(2024, 1, 1, tzinfo=UTC)
    rows: list[dict[str, object]] = []
    price = 100.0
    for i in range(700):
        # 周期性拉高后深跌 28%（触发 deep_drawdown <= -20%）
        phase = i % 100
        if phase < 20:
            price = 100.0 + phase * 1.5
        elif phase < 35:
            price = 130.0 - (phase - 20) * 2.5
        elif i >= 500:
            # 最后一个周期 90D 后继续阴跌，确保产生失败样本
            price = max(55.0, price * 0.995)
        else:
            price = 92.5 + (phase - 35) * 0.6
        rows.append(
            {
                "ts": (base_day + timedelta(days=i)).isoformat(),
                "open": f"{price:.2f}",
                "high": f"{price * 1.02:.2f}",
                "low": f"{price * 0.98:.2f}",
                "close": f"{price:.2f}",
                "volume": "500",
            }
        )
    res_ok = scan_historical_analogs(rows, symbol="BTCUSDT", preset="deep_drawdown")
    assert res_ok.status == "ok"
    assert res_ok.sample_count >= 5
    assert res_ok.retest_rate_30d_pct is not None
    assert len(res_ok.failed_sample_dates) >= 1


class _FakeBreadthClient:
    def __init__(
        self, *, fail_451: bool = False, fail_429: bool = False, fail_net: bool = False
    ) -> None:
        self.fail_451 = fail_451
        self.fail_429 = fail_429
        self.fail_net = fail_net
        self.ticker_calls = 0

    def get_ticker_24h(self) -> dict[str, dict[str, object]]:
        self.ticker_calls += 1
        if self.fail_451:
            raise BinanceClientError("http_451", "HTTP 451 region restricted")
        if self.fail_429:
            raise BinanceClientError("http_429", "HTTP 429 rate limited")
        if self.fail_net:
            raise BinanceClientError("network_error", "proxy unreachable")
        return {
            "BTCUSDT": {
                "price": "65000",
                "change_pct": "-1.5",
                "quote_volume": "900000000",
            },
            "SOLUSDT": {
                "price": "180",
                "change_pct": "8.2",
                "quote_volume": "450000000",
            },
            "SUIUSDT": {
                "price": "3.2",
                "change_pct": "12.4",
                "quote_volume": "220000000",
            },
            "DOGEUSDT": {
                "price": "0.18",
                "change_pct": "-4.0",
                "quote_volume": "180000000",
            },
        }

    def get_all_premium_index(self) -> dict[str, dict[str, str]]:
        return {
            "BTCUSDT": {"lastFundingRate": "0.0001"},
            "SOLUSDT": {"lastFundingRate": "0.00005"},
            "SUIUSDT": {"lastFundingRate": "-0.00035"},
            "DOGEUSDT": {"lastFundingRate": "0.0001"},
        }

    def get_klines(
        self, symbol: str, interval: str = "1d", limit: int = 90
    ) -> list[dict[str, object]]:
        t0 = datetime(2026, 2, 1, tzinfo=UTC)
        rows: list[dict[str, object]] = []
        for i in range(limit):
            if symbol == "BTCUSDT":
                px = 68000.0 - i * 40.0
                if i >= limit - 5:
                    px = 60000.0
            elif symbol == "SUIUSDT":
                px = 2.0 + i * 0.015
            else:
                px = 150.0 + i * 0.3
            rows.append(
                {
                    "ts": (t0 + timedelta(days=i)).isoformat(),
                    "open": f"{px:.4f}",
                    "high": f"{px * 1.02:.4f}",
                    "low": f"{px * 0.98:.4f}",
                    "close": f"{px:.4f}",
                    "volume": "1000" if i < limit - 1 else "2800",
                    "quote_volume": "1000000",
                    "taker_buy_base_volume": "650",
                    "taker_buy_quote_volume": "650000",
                }
            )
        return rows

    def get_spot_klines(
        self, symbol: str, interval: str = "1h", limit: int = 24
    ) -> list[dict[str, object]]:
        return self.get_klines(symbol, interval, limit)


def test_market_breadth_is_ephemeral_zero_disk_and_honest_on_451(tmp_path: Path) -> None:
    client = _FakeBreadthClient(fail_451=False)
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    scanner = MarketBreadthScanner(client, now_fn=lambda: now)
    res = scanner.scan(watchlist_symbols=["BTCUSDT"], top_n=50)
    assert res.status == "ok"
    assert res.universe_size == 4
    outside = [c for c in res.candidates if not c.in_watchlist]
    assert len(outside) >= 2
    assert any(c.symbol == "SUIUSDT" and c.tag == "resilient_divergence" for c in res.candidates)
    # 5 分钟内命中缓存
    res_cached = scanner.scan(watchlist_symbols=["BTCUSDT"], top_n=50)
    assert res_cached.status == "ok"
    assert client.ticker_calls == 1
    # 零磁盘行情库写入
    assert list(tmp_path.glob("*.db")) == []

    # US 节点 451 / 429 / 网络故障均诚实披露
    blocked = MarketBreadthScanner(_FakeBreadthClient(fail_451=True), now_fn=lambda: now)
    res_451 = blocked.scan(watchlist_symbols=["BTCUSDT"], force=True)
    assert res_451.status == "region_restricted"

    limited = MarketBreadthScanner(_FakeBreadthClient(fail_429=True), now_fn=lambda: now)
    assert limited.scan(watchlist_symbols=["BTCUSDT"], force=True).status == "rate_limited"

    offline = MarketBreadthScanner(_FakeBreadthClient(fail_net=True), now_fn=lambda: now)
    res_net = offline.scan(watchlist_symbols=["BTCUSDT"], force=True)
    assert res_net.status == "upstream_unavailable"
    assert res_net.error_detail == "proxy unreachable"


def test_breadth_tags_and_research_emphasis_cleanup_cover_all_enums_and_dangling_tokens() -> None:
    from prophex_gateway.models.research import ResearchComparisonRow, ResearchSection
    from prophex_gateway.services.research.evidence_formatter import (
        fmt_breadth_tag,
        fmt_status_label,
    )
    from prophex_gateway.services.research.research_prompts import (
        enforce_research_document_emphasis,
    )

    for tag in ("leader", "resilient_divergence", "funding_squeeze", "watchlist_peer", "weak"):
        zh_label = fmt_breadth_tag(tag, language="zh-CN")
        en_label = fmt_breadth_tag(tag, language="en-US")
        assert zh_label != tag
        assert en_label != tag
    assert fmt_status_label("not_scanned", language="zh-CN") == "尚未扫描"
    assert fmt_status_label("not_scanned", language="en-US") == "not scanned"

    title, summary, sections, rows, counter = enforce_research_document_emphasis(
        title="!!标题孤立标记",
        executive_summary="卖方占优；!!期权 40,000 看跌墙叠加 --空头趋势--，Price -- neutral -- holds.",
        sections=[
            ResearchSection(
                section_id="s1",
                heading="章节",
                body="++未闭合多头，但保留 !!完整警示!! 与 **正常加粗**。",
                cited_card_ids=[],
            )
        ],
        comparison_table=[
            ResearchComparisonRow(subject="BTC", stage="震荡", key_levels="40,000", stance="**防守")
        ],
        counter_evidence=["!!孤立警示反证"],
    )
    assert title == "标题孤立标记"
    assert "!!期权" not in summary
    assert "期权 40,000" in summary
    assert "--空头趋势--" in summary
    assert " -- neutral -- " in summary
    assert "++未闭合" not in sections[0].body
    assert "!!完整警示!!" in sections[0].body
    assert "**正常加粗**" in sections[0].body
    assert rows[0].stance == "防守"
    assert counter == ["孤立警示反证"]


def test_report_review_aggregate_and_diff_to_now() -> None:
    t0 = datetime(2026, 5, 20, 8, 0, tzinfo=UTC)
    plan_a = ExecutionPlan(
        plan_id="p_long",
        direction="long",
        setup="breakout_retest",
        entry_price_hint="64000",
        stop_loss="62000",
        invalidation_level="62000",
        selected_target="68000",
        grade="A",
        status="actionable",
    )
    rpt1 = AnalysisReport(
        report_id="rpt_1",
        task_id="t_1",
        symbol="BTCUSDT",
        status="completed",
        created_at=t0,
        updated_at=t0,
        summary=ReportSummary(
            direction="long", confidence="78%", thesis="突破回踩做多", primary_timeframe="4h"
        ),
        structured_levels=StructuredLevels(invalidation_level="62000", target_level="68000"),
        execution_plans=ExecutionPlans(
            selected_direction="long",
            ruling_state="actionable_selected",
            selected_plan="p_long",
            candidates=[plan_a],
            long_plan=plan_a,
        ),
        live_price="64100",
    )
    rpt2 = rpt1.model_copy(
        update={
            "report_id": "rpt_2",
            "task_id": "t_2",
            "summary": ReportSummary(
                direction="long", confidence="55%", thesis="试探多单", primary_timeframe="1h"
            ),
        }
    )
    outcomes = {
        "rpt_1": ReportPlanOutcome(
            report_id="rpt_1",
            symbol="BTCUSDT",
            timeframe="4h",
            status="tp1_hit",
            direction="long",
            setup="breakout_retest",
            entry_price="64000",
            invalidation_level="62000",
            tp1_price="68000",
            bars_evaluated=12,
            realized_r="2.0",
            mfe_r="2.4",
            mae_r="-0.3",
        ),
        "rpt_2": ReportPlanOutcome(
            report_id="rpt_2",
            symbol="BTCUSDT",
            timeframe="1h",
            status="invalidated",
            direction="long",
            setup="breakout_retest",
            entry_price="64000",
            invalidation_level="62000",
            tp1_price="68000",
            bars_evaluated=8,
            realized_r="-1.0",
            mfe_r="0.2",
            mae_r="-1.0",
        ),
    }
    decisions = {
        "rpt_1": ReportUserDecision(
            report_id="rpt_1", status="adopted", note="照单执行", updated_at=t0
        ),
        "rpt_2": ReportUserDecision(
            report_id="rpt_2", status="skipped", note="盘口太弱跳过", updated_at=t0
        ),
    }

    agg = aggregate_report_outcomes(
        [(rpt1, outcomes["rpt_1"]), (rpt2, outcomes["rpt_2"])],
        decisions=decisions,
        as_of=t0 + timedelta(days=2),
    )
    assert agg.total_reports == 2
    assert agg.overall.wins == 1
    assert agg.overall.losses == 1
    assert agg.overall.win_rate_pct == 50.0
    by_dec = {item.bucket: item for item in agg.by_user_decision}
    assert by_dec["adopted"].win_rate_pct == 100.0
    assert by_dec["skipped"].win_rate_pct == 0.0

    diff = build_report_to_now_diff(
        report=rpt1,
        outcome=outcomes["rpt_1"],
        current_price="67500",
        current_derivatives=None,
        user_decision=decisions["rpt_1"],
        as_of=t0 + timedelta(days=1),
    )
    assert diff.symbol == "BTCUSDT"
    assert diff.outcome_status == "tp1_hit"
    assert diff.price_change_pct is not None and diff.price_change_pct > 5.0
    assert diff.user_decision is not None and diff.user_decision.status == "adopted"
