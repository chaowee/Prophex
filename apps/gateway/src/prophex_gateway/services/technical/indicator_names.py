"""指标序列键 → 人类可读名称的唯一映射。

识别标题、报告读时净化与前端标签都从这里取同一份名称；新增指标序列时只改这一处。
"""

from __future__ import annotations

import re
from typing import Final

from prophex_gateway.localization import localize

_IND_KEY_RE = re.compile(r"^([A-Za-z0-9_]+)(?:\(([^)]*)\))?$")

_INDICATOR_BASES: Final[tuple[str, ...]] = (
    "macd",
    "macd_histogram",
    "macd_dif",
    "rsi",
    "stochrsi",
    "stoch_rsi",
    "stoch_rsi_k",
    "stoch_rsi_d",
    "mfi",
    "kdj",
    "kdj_k",
    "kdj_d",
    "kdj_j",
    "cci",
    "cvd",
    "obv",
    "vr",
    "pvt",
)

_RAW_TOKEN_RE: Final = re.compile(
    r"\b(" + "|".join(re.escape(key.upper()) for key in _INDICATOR_BASES) + r")\b",
    re.IGNORECASE,
)


def _indicator_title(base: str, language: str) -> str:
    return localize(f"indicator.{base}.title", language, fallback=base.upper())


def _indicator_short(base: str, language: str) -> str:
    return localize(f"indicator.{base}.short", language, fallback=base.upper())


def format_divergence_indicator_names(raw_key: str) -> tuple[str, str, str, str]:
    """将底层指标序列键（如 `macd_histogram(12,26,9)`）转为 `(title_zh, detail_zh, title_en, detail_en)`。"""
    cleaned = raw_key.strip()
    match = _IND_KEY_RE.match(cleaned)
    base = (match.group(1) if match else cleaned).lower()
    params = (match.group(2) or "").replace(" ", "") if match else ""
    zh_title = _indicator_title(base, "zh-CN")
    en_title = _indicator_title(base, "en-US")
    zh_short = _indicator_short(base, "zh-CN")
    en_short = _indicator_short(base, "en-US")
    zh_detail = f"{zh_short}({params})" if params else zh_short
    en_detail = f"{en_short}({params})" if params else en_short
    return zh_title, zh_detail, en_title, en_detail


def has_raw_indicator_token(text: str | None) -> bool:
    return bool(text and _RAW_TOKEN_RE.search(text))


def heal_raw_indicator_tokens(text: str | None, *, language: str | None = None) -> str | None:
    """把正文里残留的 `MACD_HISTOGRAM` 等裸键替换成可读名；未登记的键原样保留。"""
    if not text or not _RAW_TOKEN_RE.search(text):
        return text
    return _RAW_TOKEN_RE.sub(
        lambda match: localize(
            f"indicator.{match.group(1).lower()}.title",
            language,
            fallback=match.group(1),
        ),
        text,
    )


__all__ = [
    "format_divergence_indicator_names",
    "has_raw_indicator_token",
    "heal_raw_indicator_tokens",
]
