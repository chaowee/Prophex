"""指标序列键 → 人类可读名称的唯一映射。

识别标题、报告读时净化与前端标签都从这里取同一份名称；新增指标序列时只改这一处。
"""

from __future__ import annotations

import re
from typing import Final

_IND_KEY_RE = re.compile(r"^([A-Za-z0-9_]+)(?:\(([^)]*)\))?$")

_ZH_INDICATOR_TITLES: Final[dict[str, tuple[str, str]]] = {
    "macd": ("MACD", "MACD"),
    "macd_histogram": ("MACD 柱体", "MACD 柱"),
    "macd_dif": ("MACD 快线", "MACD 快线"),
    "rsi": ("RSI", "RSI"),
    "stochrsi": ("StochRSI", "StochRSI"),
    "stoch_rsi": ("StochRSI", "StochRSI"),
    "stoch_rsi_k": ("StochRSI", "StochRSI"),
    "stoch_rsi_d": ("StochRSI", "StochRSI"),
    "mfi": ("MFI 资金流", "MFI"),
    "kdj": ("KDJ", "KDJ"),
    "kdj_k": ("KDJ", "KDJ"),
    "kdj_d": ("KDJ", "KDJ"),
    "kdj_j": ("KDJ", "KDJ"),
    "cci": ("CCI 顺势线", "CCI"),
    "cvd": ("CVD 主动流", "CVD"),
    "obv": ("OBV 能量潮", "OBV"),
    "vr": ("VR 容量比", "VR"),
    "pvt": ("PVT 价量线", "PVT"),
}

_EN_INDICATOR_TITLES: Final[dict[str, tuple[str, str]]] = {
    "macd": ("MACD", "MACD"),
    "macd_histogram": ("MACD Hist", "MACD Hist"),
    "macd_dif": ("MACD DIF", "MACD DIF"),
    "rsi": ("RSI", "RSI"),
    "stochrsi": ("StochRSI", "StochRSI"),
    "stoch_rsi": ("StochRSI", "StochRSI"),
    "stoch_rsi_k": ("StochRSI", "StochRSI"),
    "stoch_rsi_d": ("StochRSI", "StochRSI"),
    "mfi": ("MFI", "MFI"),
    "kdj": ("KDJ", "KDJ"),
    "kdj_k": ("KDJ", "KDJ"),
    "kdj_d": ("KDJ", "KDJ"),
    "kdj_j": ("KDJ", "KDJ"),
    "cci": ("CCI", "CCI"),
    "cvd": ("CVD", "CVD"),
    "obv": ("OBV", "OBV"),
    "vr": ("VR", "VR"),
    "pvt": ("PVT", "PVT"),
}

_RAW_TOKEN_RE: Final = re.compile(
    r"\b(" + "|".join(re.escape(key.upper()) for key in _ZH_INDICATOR_TITLES) + r")\b",
    re.IGNORECASE,
)


def format_divergence_indicator_names(raw_key: str) -> tuple[str, str, str, str]:
    """将底层指标序列键（如 `macd_histogram(12,26,9)`）转为 `(title_zh, detail_zh, title_en, detail_en)`。"""
    cleaned = raw_key.strip()
    match = _IND_KEY_RE.match(cleaned)
    base = (match.group(1) if match else cleaned).lower()
    params = (match.group(2) or "").replace(" ", "") if match else ""
    zh_title, zh_short = _ZH_INDICATOR_TITLES.get(base, (base.upper(), base.upper()))
    en_title, en_short = _EN_INDICATOR_TITLES.get(base, (base.upper(), base.upper()))
    zh_detail = f"{zh_short}({params})" if params else zh_short
    en_detail = f"{en_short}({params})" if params else en_short
    return zh_title, zh_detail, en_title, en_detail


def has_raw_indicator_token(text: str | None) -> bool:
    return bool(text and _RAW_TOKEN_RE.search(text))


def heal_raw_indicator_tokens(text: str | None, *, english: bool = False) -> str | None:
    """把正文里残留的 `MACD_HISTOGRAM` 等裸键替换成可读名；未登记的键原样保留。"""
    if not text or not _RAW_TOKEN_RE.search(text):
        return text
    table = _EN_INDICATOR_TITLES if english else _ZH_INDICATOR_TITLES
    return _RAW_TOKEN_RE.sub(
        lambda match: table.get(match.group(1).lower(), (match.group(1),))[0], text
    )


__all__ = [
    "format_divergence_indicator_names",
    "has_raw_indicator_token",
    "heal_raw_indicator_tokens",
]
