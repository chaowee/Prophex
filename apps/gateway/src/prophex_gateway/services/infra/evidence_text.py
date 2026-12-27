"""结构化读数的证据行组装：提示词与报告快照共用，不依赖提示词包。"""

from __future__ import annotations

from prophex_gateway.localization import localize
from prophex_gateway.models.technical import DerivativeMarketContext


def sentiment_evidence_lines(context: DerivativeMarketContext, language: str) -> list[str]:
    """情绪附录的证据行，按输出语言现造（EN 运行拿英文行，ZH 运行与采集面同句）。

    采集层持久化进行情库的 `sentiment_evidence` 是中文面——行情库与某一次运行的
    输出语言无关，存储的语言不能跟着运行走。所以提示词与报告快照（同一份定形）
    在**构建时**从结构化读数重建这一列：中文面与 `build_sentiment_evidence`
    的既有句子逐字一致（zh 运行不变），英文面是它的镜像。缺格不造行（与采集层
    同一判据：没有的读数不假装有）；分位缺失时整个后缀不发，不写"无分位"。
    """

    def percentile_suffix(field: str | None) -> str:
        if not field:
            return ""
        rank = f"p{field}"
        return localize("evidence.percentile_suffix", language, rank=rank)

    lines: list[str] = []
    if context.funding_rate:
        change = context.funding_rate_change_bps or "--"
        lines.append(
            localize(
                "evidence.funding_rate",
                language,
                value=context.funding_rate,
                change=change,
            )
        )
    if context.open_interest_change_pct:
        lines.append(
            localize(
                "evidence.open_interest_change",
                language,
                value=context.open_interest_change_pct,
            )
        )
    if context.global_long_short_ratio:
        change = context.global_long_short_ratio_change_pct or "--"
        lines.append(
            localize(
                "evidence.global_long_short",
                language,
                value=context.global_long_short_ratio,
                change=change,
                suffix=percentile_suffix(context.global_long_short_ratio_window_percentile),
            )
        )
    if context.taker_buy_sell_ratio:
        change = context.taker_buy_sell_ratio_change_pct or "--"
        lines.append(
            localize(
                "evidence.taker_5m",
                language,
                value=context.taker_buy_sell_ratio,
                change=change,
            )
        )
    if context.taker_buy_sell_ratio_1h:
        lines.append(
            localize(
                "evidence.taker_1h",
                language,
                value=context.taker_buy_sell_ratio_1h,
                suffix=percentile_suffix(context.taker_buy_sell_ratio_1h_window_percentile),
            )
        )
    return lines
