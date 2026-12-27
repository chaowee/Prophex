from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import cast

import httpx
import pytest

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    MarketFactsBlock,
    PromptBuildRequest,
    PromptBuildResult,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.market.binance_client import (
    BinanceClient,
    BinanceClientError,
)
from prophex_gateway.services.market.market_sentiment import build_sentiment_evidence
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.refresh_backoff import localized_refresh_reason
from prophex_gateway.services.market.request_budget import BinanceRequestBudget
from prophex_gateway.services.market.sentiment_snapshot import (
    compute_sentiment_window,
    format_sentiment_window,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService


def test_market_window_uses_latest_timestamped_values_and_real_premium() -> None:
    result = compute_sentiment_window(
        {
            "funding": [
                {"fundingRate": "0.0001", "fundingTime": "1"},
                {"fundingRate": "0.0003", "fundingTime": "2"},
            ],
            "oi_stats": [
                {"sumOpenInterest": "100", "sumOpenInterestValue": "1000", "timestamp": "1"},
                {"sumOpenInterest": "120", "sumOpenInterestValue": "1200", "timestamp": "2"},
            ],
            "global_ratio": [
                {"longShortRatio": "1.0", "timestamp": "1"},
                {"longShortRatio": "2.4", "timestamp": "2"},
            ],
            "top_account_ratio": [],
            "top_position_ratio": [],
            "taker_ratio": [
                {"buySellRatio": "0.9", "timestamp": "1"},
                {"buySellRatio": "1.1", "timestamp": "2"},
            ],
            "premium": {"markPrice": "101", "indexPrice": "100", "lastFundingRate": "0.009"},
        }
    )
    formatted = format_sentiment_window(result)
    assert formatted["funding_rate"] == "0.0003"
    assert formatted["funding_rate_previous"] == "0.0001"
    assert formatted["open_interest"] == "1200"
    assert formatted["open_interest_previous"] == "1000"
    assert formatted["open_interest_window_mean"] == "1100"
    assert formatted["sentiment_direction"] == "neutral"
    assert formatted["sentiment_direction_capped"] == "true"
    assert formatted["crowding_state"] == "crowded_longs"
    assert formatted["premium_index"] == "0.01000000"
    assert formatted["premium_index"] != "0.009"
    # taker 比给了两根，变化幅度必须算得出来——曾因抓取 limit=1 这格永远为空，
    # 报告把它记成"无法判断偏卖力量是加速还是钝化"的数据缺口（②）。
    assert formatted["taker_buy_sell_ratio"] == "1.1"
    assert formatted["taker_buy_sell_ratio_change_pct"] == "+22.22%"


def test_sentiment_evidence_reports_only_raw_readings() -> None:
    """采集侧证据行只报原始读数：判定已归 Sentiment 角色，采集层没有判定可报。

    「判定为 X」那四行从前吃的是硬编码 unknown，靠"unknown 不产证据行"的守卫才没撒谎；
    输入删掉后，任何判定文本都不可能再从这条链上长出来。
    """
    evidence = build_sentiment_evidence(
        funding_current=None,
        funding_change_bps=None,
        open_interest_change_pct=None,
        global_ratio=None,
        global_ratio_change_pct=None,
        taker_ratio=None,
        taker_ratio_change_pct=None,
    )
    assert evidence == [], "没有任何读数时不应产出证据行"

    known = build_sentiment_evidence(
        funding_current="0.0001",
        funding_change_bps="-0.3bps",
        open_interest_change_pct="-0.09%",
        global_ratio="1.4697",
        global_ratio_change_pct="-0.37%",
        taker_ratio="0.3551",
        taker_ratio_change_pct="+22.22%",
    )
    assert len(known) == 4, "四路读数各产一行"
    assert all("判定为" not in item for item in known), "采集侧证据不得出现判定文本"


def test_compute_sentiment_window_carries_only_deterministic_crowding_state() -> None:
    """拥挤格改为确定性动态判定；其余三态仍归 Sentiment 角色。"""
    result = compute_sentiment_window(
        {
            "funding": [{"fundingRate": "0.0001", "fundingTime": "1"}],
            "oi_stats": [{"sumOpenInterestValue": "1000", "timestamp": "1"}],
            "global_ratio": [{"longShortRatio": "2.4", "timestamp": "1"}],
            "top_account_ratio": [],
            "top_position_ratio": [],
            "taker_ratio": [{"buySellRatio": "1.1", "timestamp": "1"}],
            "premium": {"markPrice": "101", "indexPrice": "100", "lastFundingRate": "0.009"},
        }
    )
    assert result["crowding_state"] == "crowded_longs"
    assert result["crowding_basis"] == "fixed_threshold_fallback"
    assert result["crowding_high_pct"] == "95"
    assert result["crowding_low_pct"] == "5"
    assert result["realized_vol_percentile"] is None
    for state_key in ("positioning_state", "flow_state", "leverage_regime"):
        assert state_key not in result, f"窗口产物不应再有三态占位键：{state_key}"
    evidence = result.get("evidence") or []
    assert isinstance(evidence, list), "evidence 应恒为列表"
    assert all("判定为" not in str(item) for item in evidence), "evidence 里不应出现判定文本"


def test_derivatives_are_available_as_cross_timeframe_background() -> None:
    context = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 7, 18, tzinfo=timezone.utc),
        funding_rate="0.0001",
        open_interest="1200",
        open_interest_previous="1000",
        open_interest_window_mean="1100",
        open_interest_horizons={"5m": "1.00%", "1h": "2.00%", "4h": "3.00%"},
        premium_index="0.01000000",
        premium_index_trend="rising",
    )
    report = AnalysisReport(
        report_id="rpt_background",
        task_id="task_background",
        symbol="BTCUSDT",
        status="completed",
        derivatives_context=context,
    )
    assert report.derivatives_context is context
    assert context.premium_observation_window == "1h_x_24"
    assert context.funding_rate == "0.0001"
    assert "funding_rate" not in MarketAnalysisSnapshot.model_fields


def test_the_report_carries_sentiment_states_apart_from_the_collected_context() -> None:
    """判定与采集分区：判定值住在 `sentiment_states`，不混进 `derivatives_context`。

    旧载荷没有这一格照旧读得出（带默认值）；`classified_by` 说明判定出自谁。
    """
    from prophex_gateway.models.technical import SentimentStates

    report = AnalysisReport(
        report_id="rpt_states",
        task_id="task_states",
        symbol="BTCUSDT",
        status="completed",
        sentiment_states=SentimentStates(
            leverage_regime="long_buildup",
            crowding_state="balanced",
        ),
    )
    assert report.sentiment_states is not None
    assert report.sentiment_states.classified_by == "Sentiment"
    assert report.derivatives_context is None

    legacy = AnalysisReport.model_validate(
        {
            "report_id": "rpt_legacy",
            "task_id": "task_legacy",
            "symbol": "BTCUSDT",
            "status": "completed",
        }
    )
    assert legacy.sentiment_states is None


def test_the_assembler_takes_the_sentiment_states_from_the_last_sentiment_pop() -> None:
    """装配链：校验过的 Sentiment POP 是报告里四状态的唯一来源；没有 Sentiment 时缺席。"""
    from datetime import datetime as dt

    from prophex_gateway.models.prompting import (
        PersonaExecutionResult,
        PersonaPop,
        PersonaPopAnalysis,
        PersonaType,
        PopValidationResult,
    )
    from prophex_gateway.models.reports import PersonaView
    from prophex_gateway.models.technical import SentimentStates
    from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService

    def _result(persona: PersonaType, states: SentimentStates | None) -> PersonaExecutionResult:
        return PersonaExecutionResult.model_construct(
            persona=persona,
            validation=PopValidationResult(
                pop=PersonaPop(
                    persona=persona,
                    analysis=PersonaPopAnalysis(direction="neutral", confidence=0.5),
                    generated_at=dt(2026, 10, 11, tzinfo=timezone.utc),
                    sentiment_states=states,
                )
            ),
        )

    assembler = ReportAssemblerService()
    report = assembler.assemble(
        task_id="task_states",
        symbol="BTCUSDT",
        persona_results=[
            _result(
                "Sentiment",
                SentimentStates(crowding_state="crowded_longs", leverage_regime="mixed"),
            )
        ],
        status="completed",
    )
    assert report.sentiment_states is not None
    assert report.sentiment_states.crowding_state == "crowded_longs"
    assert report.sentiment_states.leverage_regime == "mixed"

    bare = assembler.assemble(
        task_id="task_states",
        symbol="BTCUSDT",
        persona_results=[_result("Technical", None)],
        status="completed",
    )
    assert bare.sentiment_states is None
    assert all(view.persona != "Sentiment" for view in bare.persona_views)
    assert isinstance(bare.persona_views[0], PersonaView)


def test_prompt_marks_derivatives_as_background_not_timeframe_evidence() -> None:
    """_render_full_prompt 必须把衍生品标记为跨周期背景，而非 K 线周期证据。"""
    result = PromptBuildResult.model_construct(
        persona="Technical",
        output_language="zh-CN",
        market_facts=MarketFactsBlock(symbol="BTCUSDT", timeframe="1h", live_price="100000"),
        derivatives_context=DerivativeMarketContext(
            symbol="BTCUSDT",
            collected_at=datetime(2026, 7, 18, tzinfo=timezone.utc),
            funding_rate="0.0001",
        ),
        deterministic_analysis=DeterministicAnalysisBundle.model_construct(
            technical_assessment=TechnicalAssessmentBlock.model_construct(
                trend_bias="neutral",
                structure_state="range",
                momentum_bias="neutral",
                volume_confirmation="unavailable",
                volatility_regime="unknown",
                breakout_validity="unclear",
                data_quality="low",
            ),
            sentiment_assessment=SentimentAssessmentBlock.model_construct(
                sentiment_bias="neutral",
                price_oi_state="insufficient",
                crowding_longs_risk="unknown",
                crowding_shorts_risk="unknown",
                flow_confirmation="unavailable",
                data_quality="low",
            ),
        ),
    )
    request = PromptBuildRequest.model_construct()
    prompt_text = PromptBuilderService()._render_full_prompt(result, request)
    assert "跨周期衍生品市场背景" in prompt_text
    assert "不得当成 K 线周期趋势" in prompt_text
    assert "never treat it as a candle-timeframe trend" not in prompt_text

    en_prompt = PromptBuilderService()._render_full_prompt(
        result.model_copy(update={"output_language": "en-US"}), request
    )
    assert "never treat it as a candle-timeframe trend" in en_prompt


class _FakeBinance:
    egress_fingerprint = "direct"

    def get_funding_rate_history(self, symbol: str, limit: int) -> list[dict[str, str]]:
        return [
            {"fundingRate": "0.0001", "fundingTime": "1"},
            {"fundingRate": "0.0002", "fundingTime": "2"},
            {"fundingRate": "0.0003", "fundingTime": "3"},
        ]

    def get_open_interest_stats(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        return [
            {"sumOpenInterest": "100", "sumOpenInterestValue": "1000", "timestamp": "1"},
            {"sumOpenInterest": "120", "sumOpenInterestValue": "1200", "timestamp": "2"},
        ]

    def get_global_long_short_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        if period == "1h":
            return [
                {"longShortRatio": f"{0.9 + idx * 0.01:.2f}", "timestamp": str(idx + 1)}
                for idx in range(29)
            ] + [{"longShortRatio": "1.2", "timestamp": "30"}]
        return [
            {"longShortRatio": "1.0", "timestamp": "1"},
            {"longShortRatio": "1.2", "timestamp": "2"},
        ]

    def get_top_trader_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        return [{"longShortRatio": "1.1", "timestamp": "2"}]

    def get_top_trader_long_short_position_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        if period == "1h":
            return [
                {"longShortRatio": f"{0.9 + idx * 0.01:.2f}", "timestamp": str(idx + 1)}
                for idx in range(29)
            ] + [{"longShortRatio": "1.2", "timestamp": "30"}]
        return [{"longShortRatio": "1.2", "timestamp": "2"}]

    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        if period == "1h":
            return [
                {"buySellRatio": f"{0.8 + idx * 0.01:.2f}", "timestamp": str(idx + 1)}
                for idx in range(29)
            ] + [{"buySellRatio": "1.1", "timestamp": "30"}]
        return [
            {"buySellRatio": "1.0", "timestamp": "1"},
            {"buySellRatio": "1.1", "timestamp": "2"},
        ]

    def get_premium_index(self, symbol: str) -> dict[str, str]:
        return {"markPrice": "101", "indexPrice": "100"}

    def get_premium_index_klines(
        self, symbol: str, interval: str, limit: int
    ) -> list[dict[str, str]]:
        return [{"close": "0.001", "timestamp": "1"}, {"close": "0.002", "timestamp": "2"}]

    def get_klines(
        self, symbol: str, interval: str = "1h", limit: int = 240
    ) -> list[dict[str, str]]:
        return [
            {"close": "100", "timestamp": "1"},
            {"close": "101", "timestamp": "2"},
        ]


class _PartialFakeBinance(_FakeBinance):
    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        from prophex_gateway.services.market.binance_client import BinanceClientError

        raise BinanceClientError("invalid_taker_ratio")


def test_build_derivatives_context_uses_current_usd_oi_and_sentiment_direction() -> None:
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, _FakeBinance()),
    )
    context = service.build_derivatives_context("BTCUSDT")

    assert context.sentiment_collection_status == "complete"
    assert context.funding_rate == "0.0003"
    assert context.open_interest == "1200"
    assert context.open_interest_previous == "1000"
    assert context.open_interest_window_mean == "1100"
    assert context.open_interest_horizons == {"5m": "+20.00%", "1h": "+20.00%", "4h": "+20.00%"}
    # 与 OI 三窗口同周期配对的价格变化：价格×持仓判定的价格腿。
    assert context.price_change_horizons == {"5m": "+1.00%", "1h": "+1.00%", "4h": "+1.00%"}
    # 自身分位：替身只有两行分布，当前值是最大值 → p100；判定语言吃的是它。
    assert context.global_long_short_ratio_window_percentile == "100"
    assert context.top_trader_long_short_position_ratio_window_percentile == "100"
    assert context.taker_buy_sell_ratio_1h == "1.1"
    assert context.taker_buy_sell_ratio_1h_window_percentile == "100"
    assert context.crowding_high_pct == "95"
    assert context.crowding_low_pct == "5"
    assert context.crowding_state == "crowded_longs"
    assert context.sentiment_direction == "neutral"
    assert context.sentiment_direction_capped is True


def test_build_derivatives_context_marks_only_failed_sources_partial() -> None:
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()),
        binance_client=cast(BinanceClient, _PartialFakeBinance()),
    )
    context = service.build_derivatives_context("BTCUSDT")

    assert context.sentiment_collection_status == "partial"
    # 覆写的替身对 5m/1h 两个周期都抛错：taker 的当前读数与判定分布同缺。
    assert context.sentiment_missing_sources == ["taker_ratio", "taker_ratio_1h"]
    assert context.funding_rate == "0.0003"
    assert context.open_interest == "1200"


class _TaskServiceStub:
    def get_symbol_status(self, symbol: str) -> str:
        return "idle"


class _DashboardMarketFake:
    egress_fingerprint = "direct"

    def __init__(self) -> None:
        self.chart_calls = 0
        self.chart_started = threading.Event()
        self.release_chart = threading.Event()
        #: `None` = 这一路没走到那道门；`False` = 走到了却**没人放行**（超时自己放行的）。
        #: 门的返回值不丢：丢了之后"没放行"与"放行了"在断言上长得一样，只是慢一秒。
        self.chart_gate_released: bool | None = None

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        return {"BTCUSDT": {"price": "101", "change_pct": "1.25", "volume": "1000"}}

    def get_klines(
        self, symbol: str, interval: str, limit: int, end_time: object = None
    ) -> list[dict[str, str]]:
        self.chart_calls += 1
        self.chart_started.set()
        self.chart_gate_released = self.release_chart.wait(timeout=1)
        return [
            {
                "ts": "2026-07-18T00:00:00+00:00",
                "open": "100",
                "high": "102",
                "low": "99",
                "close": "101",
                "volume": "1000",
            }
        ]

    def get_funding_rate(self, symbol: str) -> str:
        raise AssertionError("dashboard detail must not collect funding")

    def get_open_interest(self, symbol: str) -> str:
        raise AssertionError("dashboard detail must not collect open interest")


class _ColdStartMarketFake:
    egress_fingerprint = "direct"

    def __init__(self) -> None:
        self.symbol_calls = 0
        self.ticker_calls = 0
        self.refresh_started = threading.Event()
        self.release_refresh = threading.Event()
        self.refresh_gate_released: bool | None = None

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        self.symbol_calls += 1
        self.refresh_started.set()
        self.refresh_gate_released = self.release_refresh.wait(timeout=1)
        return [{"symbol": "BTCUSDT"}]

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        self.ticker_calls += 1
        return {"BTCUSDT": {"price": "101", "change_pct": "1.25"}}


def _seed_live_market_snapshot(service: MarketService) -> None:
    service.refresh_readiness(force=True)


def test_dashboard_detail_uses_snapshot_without_derivatives_requests() -> None:
    fake = _DashboardMarketFake()
    service = MarketService(
        task_service=_TaskServiceStub(), binance_client=cast(BinanceClient, fake)
    )
    _seed_live_market_snapshot(service)

    detail = service.get_symbol_detail("BTCUSDT")

    assert detail.market.price == "101"
    assert detail.market.badges == []


def test_chart_requests_share_short_lived_cache_and_inflight_fetch() -> None:
    """短 TTL 缓存与 single-flight 去重——**只含已收盘那一屏**上还有这两样。

    含形成中那根的一屏刻意不进缓存（那根每个 tick 都在变），于是它既不去重也不复用；
    这条性质在本用例末尾用同一套装置反向钉一下。
    """
    fake = _DashboardMarketFake()
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()), binance_client=cast(BinanceClient, fake)
    )
    _seed_live_market_snapshot(service)
    # 健康态：stream ticker 新鲜 + 只含已收盘 → latest 走短 TTL 缓存 + single-flight 去重
    service._symbol_service.__dict__["stream_ticker_is_fresh"] = lambda *_: True
    service._symbol_service.__dict__["any_stream_ticker_is_fresh"] = lambda *_: True

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            service.get_chart_window,
            "BTCUSDT",
            timeframe="1h",
            limit=400,
            include_forming=False,
        )
        assert fake.chart_started.wait(timeout=1)
        second = executor.submit(
            service.get_chart_window,
            "BTCUSDT",
            timeframe="1h",
            limit=400,
            include_forming=False,
        )
        time.sleep(0.02)
        fake.release_chart.set()
        assert first.result(timeout=1).points[0].close == "101"
        assert second.result(timeout=1).points[0].close == "101"

    service.get_chart_window("BTCUSDT", timeframe="1h", limit=400, include_forming=False)
    assert fake.chart_calls == 1
    assert fake.chart_gate_released is True, (
        "`False` 表示没人放行、替身等超时后自己走了：那道「第一次还卡在上游」的门根本没摆出来，"
        "上面的 single-flight 结论也就没被验过"
    )

    # 反向：含形成中那根的那一屏不共享任何东西，它每次都是一次真取。
    service.get_chart_window("BTCUSDT", timeframe="1h", limit=400)
    assert fake.chart_calls == 2


def test_cold_start_readiness_refreshes_the_market_snapshot_once() -> None:
    fake = _ColdStartMarketFake()
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()), binance_client=cast(BinanceClient, fake)
    )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(service.refresh_readiness)
        assert fake.refresh_started.wait(timeout=1)
        second = executor.submit(service.refresh_readiness)
        time.sleep(0.02)
        fake.release_refresh.set()
        assert first.result(timeout=1).data_source == "live"
        assert second.result(timeout=1).data_source == "live"

    assert fake.symbol_calls == 1
    assert fake.ticker_calls == 1
    assert fake.refresh_gate_released is True, (
        "`False` 表示没人放行、替身等超时后自己走了：「第一次刷新还卡着」这个前提没摆出来，"
        "上面那两次调用合成一次也就没被验过"
    )


class _RateLimitedMarketFake:
    egress_fingerprint = "direct"

    def __init__(self) -> None:
        self.symbol_calls = 0

    def get_usdtm_symbols(self) -> list[dict[str, str]]:
        self.symbol_calls += 1
        banned_until = int((time.time() + 120) * 1000)
        raise BinanceClientError(
            "http_418", f"IP banned until {banned_until}", egress_fingerprint="direct"
        )

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        raise AssertionError("ticker must not be called after exchange-info rate limit")


def test_rate_limited_market_refresh_backs_off_even_when_forced() -> None:
    fake = _RateLimitedMarketFake()
    service = MarketService(
        task_service=cast(SymbolStatusProvider, object()), binance_client=cast(BinanceClient, fake)
    )

    first = service.refresh_readiness(force=True)
    second = service.refresh_readiness(force=True)

    assert first.data_source == "unavailable"
    assert second.data_source == "unavailable"
    assert fake.symbol_calls == 1
    assert service.refresh_backoff_retry_after() is not None
    assert "rate limited" in (localized_refresh_reason(service._last_refresh_error) or "")
    service.shutdown()


def test_request_weight_budget_limits_local_burst_before_binance_does() -> None:
    budget = BinanceRequestBudget(per_minute=600, burst=40)

    assert budget.try_acquire(40)
    assert not budget.try_acquire(1)


def test_binance_errors_do_not_retain_upstream_response_content() -> None:
    client = BinanceClient(
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(502, text="upstream echoed a secret prompt")
            )
        )
    )

    with pytest.raises(BinanceClientError, match="^http_502$") as exc_info:
        client.get_usdtm_symbols()

    assert "secret prompt" not in str(exc_info.value)
    assert exc_info.value.detail is None
    client.shutdown()
