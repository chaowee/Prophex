"""情绪附录的键集合与注解：拥挤组进了那张扁平事实表，名字必须真的在载荷里。

与 `test_technical_appendix_keys.py` 同一条判据：注解点名的每个 snake_case 标识符要么是
`SentimentFactsPlaceholder` 的字段、要么是角色真能引用的来源；附录载荷的键集合必须等于
声明的元组；受众只有 Sentiment / FinalReporter / Evaluator。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from prophex_gateway.models.prompting import PromptBuildRequest, SentimentFactsPlaceholder
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.market.market_sentiment_collector import SentimentValues
from prophex_gateway.services.prompt_builder import payloads
from prophex_gateway.services.prompt_builder.persona_layers import receives
from prophex_gateway.services.prompt_builder.sections import format_sentiment_appendix_note

_APPENDIX_KEYS = frozenset(
    {
        "available",
        "source",
        "timeframe",
        "funding_rate",
        "open_interest",
        "funding_rate_previous",
        "open_interest_previous",
        "open_interest_change_pct",
        "global_long_short_ratio",
        "global_long_short_ratio_previous",
        "top_trader_long_short_account_ratio",
        "top_trader_long_short_position_ratio",
        "taker_buy_sell_ratio",
        "mark_price",
        "index_price",
        "premium_index",
        "quote_volume_24h",
        "trade_count_24h",
        "funding_rate_change_bps",
        "global_long_short_ratio_change_pct",
        "taker_buy_sell_ratio_change_pct",
        "funding_window_mean",
        "open_interest_window_mean",
        "global_long_short_ratio_window_mean",
        "taker_buy_sell_ratio_window_mean",
        "sentiment_direction",
        "realized_vol_percentile",
        "crowding_volatility_regime",
        "crowding_high_pct",
        "crowding_low_pct",
        "crowding_state",
        "sentiment_data_completeness",
        "evidence",
        "debug",
        "notes",
    }
)
"""附录载荷的键——`sentiment_appendix` 手工列键的那一串，改一处必须改这里。"""


def _context(**overrides: object) -> DerivativeMarketContext:
    values: dict[str, object] = {
        "symbol": "BTCUSDT",
        "collected_at": datetime(2026, 11, 10, tzinfo=timezone.utc),
        "funding_rate": "0.0001",
        "realized_vol_percentile": "100",
        "crowding_volatility_regime": "high",
        "crowding_high_pct": "90",
        "crowding_low_pct": "10",
        "crowding_state": "crowded_longs",
    }
    values.update(overrides)
    return DerivativeMarketContext.model_validate(values)


def _appendix(context: DerivativeMarketContext) -> SentimentFactsPlaceholder:
    request = PromptBuildRequest.model_construct(
        derivatives_context=context,
        snapshot=MarketAnalysisSnapshot.model_construct(
            quote_volume_24h="123",
            trade_count_24h="456",
        ),
        output_language="zh-CN",
    )
    return payloads.sentiment_appendix(request)


def test_the_payload_carries_every_declared_key_and_the_declaration_is_exact() -> None:
    payload = _appendix(_context())
    dumped = payload.model_dump(mode="json")

    assert set(dumped) == _APPENDIX_KEYS
    assert set(SentimentFactsPlaceholder.model_fields) == _APPENDIX_KEYS


def test_the_crowding_group_comes_from_the_context_not_from_a_second_source() -> None:
    payload = _appendix(_context())

    assert payload.realized_vol_percentile == "100"
    assert payload.crowding_volatility_regime == "high"
    assert payload.crowding_high_pct == "90"
    assert payload.crowding_low_pct == "10"
    assert payload.crowding_state == "crowded_longs"


def test_missing_crowding_values_stay_none_instead_of_an_empty_string() -> None:
    """格式化层给 `dict[str, str]`，缺失会写成 `""`；边界处必须还原成 `None`。"""
    values = SentimentValues.from_dict(
        {
            "realized_vol_percentile": "",
            "crowding_high_pct": "",
            "crowding_low_pct": "",
        }
    )

    assert values.realized_vol_percentile is None
    assert values.crowding_high_pct is None
    assert values.crowding_low_pct is None


def test_the_note_names_only_real_fields_and_says_missing_is_not_low_volatility() -> None:
    for language in ("zh-CN", "en-US"):
        note = format_sentiment_appendix_note(language)
        named = set(re.findall(r"[a-z][a-z0-9]*_[a-z0-9_]+", note))
        assert named
        assert not named - _APPENDIX_KEYS, (
            f"{language} 注解点名了不存在的字段：{named - _APPENDIX_KEYS}"
        )

    zh = format_sentiment_appendix_note("zh-CN")
    assert "情绪附录" in zh
    assert "不是「波动很低」" in zh
    assert "确定性结论" in zh


def test_the_appendix_reaches_only_the_three_roles() -> None:
    assert receives("Sentiment", "sentiment_appendix")
    assert receives("FinalReporter", "sentiment_appendix")
    assert receives("Evaluator", "sentiment_appendix")
    assert not receives("Technical", "sentiment_appendix")
