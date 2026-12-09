"""报告正文的**数值溯源审计**：这个数字在发给模型的那份输入里出现过吗？

它不是语义校验，也不判断数字用得对不对——只回答"有没有来源"。 明确不建
"模型说得对不对"的校验层；这一层只把提示词里本来就有的规则（正文里每个数字都必须
能在给定字段里找到）变成可看见的读数。

口径（刻意保守）：
- 允许账本 = FinalReporter 这次实际收到的整份提示词里的数字，加上系统锚定过的
  `report_structured_levels`（它们由系统写回，可能不在提示词里逐字出现）。
- 正文只审两格：核心结论摘要（`report_summary_thesis`）与四章正文（`report_digest`）。**不改正文、不阻塞报告**。
- 价格类数字（|x| ≥ 100 或四位以上整数）对不上记 `warning`；其余数字对不上记 `info`。这样既抓得住"凭空价位"，
  又不会因为模型做了一次四则运算就把整份报告刷红。
- 允许四舍五入：来源 97.1234 可以支持正文里的 97.12；比较按正文写出的精度。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

from prophex_gateway.localization import normalize_output_language

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])(?:(?<!-)-(?!-)|(?<!\+)\+(?!\+))?"
    r"\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][-+]?\d+)?"
    r"(?=(?:USDT|USDC|USD|BTC|ETH|bps|bp|[KMBkmbxXrR])(?![A-Za-z0-9_])|(?![A-Za-z0-9_]))"
    r"(?!\.\d)"
)
"""一个数字 token：只避开紧贴它的 ASCII 字母/数字与小数延续点，允许英文句末句号并支持科学计数法。

不用 `\\w`：中文报告里"价格100.00"的前一个字符是汉字，`\\w` 会把整个价格挡掉。
千分位组按 `(?:,\\d{3})*` 匹配，避免 `"64,500."` 回溯成 `"64"` 或吞掉行尾逗号。
尾部使用 `(?!\\.\\d)` 而非禁用裸 `.`，使英文句末 `"999999."` / `"120.00."` 正常入账，
同时仍阻止拆分 `"12.34"` 或版本号 `"v1.2.3"`。
前导正负号只认单独的 `+` 或 `-`：未闭合的 `--64500` 或 `++64500` 按正数读取，区间 `64000-65000`
两侧各自读为正数，独立负数 `-64500` 正常保留负号。
`1h` / `RSI(14)` 按预期处理：前者尾部贴字母不取，后者括号内的 14 取。
"""

_MAX_FINDINGS = 10


@dataclass(frozen=True)
class NumberFinding:
    location: Literal["summary", "digest"]
    number: str
    severity: Literal["warning", "info"]
    where: str


def _decimal(raw: str) -> Decimal | None:
    try:
        cleaned = raw.replace(",", "").removeprefix("+")
        parsed = Decimal(cleaned)
        return parsed if parsed.is_finite() else None
    except InvalidOperation:
        return None


def _decimal_places(raw: str) -> int:
    parsed = _decimal(raw)
    if parsed is None:
        return 0
    exponent = parsed.as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def _is_price_like(raw: str, value: Decimal, unit: str | None = None) -> bool:
    """价格类的大致判据：非百分比/基点单位，且 |x| >= 100 或去前导零后有效数字 >= 4 位。

    不按"有小数点"或">=10"就判价格：风险回报比 2.5、RSI 14、比例 0.618、百分比 -74.07% 与
    小额资金费率 0.000437 都会落到 `info`；低单价资产的 4 位精度价格（如 4.4900）仍标 `warning`。
    """
    if unit in {"%", "bps"}:
        return False
    mantissa = re.split(r"[eE]", raw.replace(",", ""), maxsplit=1)[0]
    digits = mantissa.lstrip("+-").replace(".", "").lstrip("0")
    return abs(value) >= 100 or len(digits) >= 4


_INLINE_EMPHASIS = re.compile(r"(\+\+|--|!!)(?!\s)(?!\1)([^\n]*?\S|\S)\1")
_UNIT_PREFIX_RE = re.compile(
    r"^(?:\s*(%|percent\b|bps\b|bp\b|basis points?\b)|([KMB])(?![A-Za-z0-9_])|([xXrR])(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)


def _numbers_with_unit(text: str) -> list[tuple[str, Decimal, str | None]]:
    normalized = text
    while True:
        next_text = _INLINE_EMPHASIS.sub(r" \2 ", normalized)
        if next_text == normalized:
            break
        normalized = next_text
    found: list[tuple[str, Decimal, str | None]] = []
    for match in _NUMBER.finditer(normalized):
        raw = match.group(0)
        value = _decimal(raw)
        if value is None:
            continue
        tail = normalized[match.end() : match.end() + 18]
        unit_match = _UNIT_PREFIX_RE.match(tail)
        raw_unit = (
            (unit_match.group(1) or unit_match.group(2) or unit_match.group(3)).lower()
            if unit_match
            else None
        )
        unit: str | None = (
            "%"
            if raw_unit in {"%", "percent"}
            else "bps"
            if raw_unit is not None and raw_unit.startswith(("bp", "basis point"))
            else raw_unit
            if raw_unit in {"k", "m", "b", "x", "r"}
            else None
        )
        found.append((raw, value, unit))
    return found


def numbers_in(text: str) -> list[tuple[str, Decimal]]:
    """文本里所有可解析的数字（先剥除闭合内联强调标记，防止正数被前导 `--` 或 `++` 污染）。"""
    return [(raw, value) for raw, value, _unit in _numbers_with_unit(text)]


def _collect_from_value(value: Any, out: list[Decimal]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        out.append(Decimal(str(value)))
        return
    if isinstance(value, str):
        out.extend(item for _, item in numbers_in(value))
        return
    if isinstance(value, Mapping):
        for item in value.values():
            _collect_from_value(item, out)
        return
    if isinstance(value, Sequence):
        for item in value:
            _collect_from_value(item, out)


def allowed_numbers(source_text: str, structured_levels: Any = None) -> list[Decimal]:
    """这份输入能支持的去重数字集合。"""
    values: list[Decimal] = [value for _, value in numbers_in(source_text)]
    _collect_from_value(structured_levels, values)
    return list(dict.fromkeys(values))


class _AllowedLedger:
    """按精确值与目标小数位缓存来源集合，并支持比率向百分比/基点的合法量纲换算核销。"""

    def __init__(self, allowed: Iterable[Decimal]) -> None:
        self._items = tuple(dict.fromkeys(allowed))
        self._scaled_pct = tuple(item * Decimal(100) for item in self._items if abs(item) <= 10)
        self._scaled_bps = tuple(item * Decimal(10000) for item in self._items if abs(item) <= 1)
        self._scaled_k = tuple(item / Decimal(1000) for item in self._items if abs(item) >= 100)
        self._scaled_m = tuple(
            item / Decimal(1_000_000) for item in self._items if abs(item) >= 100_000
        )
        self._scaled_b = tuple(
            item / Decimal(1_000_000_000) for item in self._items if abs(item) >= 100_000_000
        )
        self._exact = frozenset(self._items)
        self._exact_pct = frozenset(self._scaled_pct)
        self._exact_bps = frozenset(self._scaled_bps)
        self._exact_k = frozenset(self._scaled_k)
        self._exact_m = frozenset(self._scaled_m)
        self._exact_b = frozenset(self._scaled_b)
        self._by_places: dict[tuple[str, int], frozenset[Decimal]] = {}

    def _matches_pool(self, mode: str, pool: tuple[Decimal, ...], raw: str, value: Decimal) -> bool:
        places = _decimal_places(raw)
        key = (mode, places)
        quantized_set = self._by_places.get(key)
        if quantized_set is None:
            scale = Decimal(1).scaleb(-places)
            computed: set[Decimal] = set()
            for candidate in pool:
                for rounding in (ROUND_HALF_UP, ROUND_HALF_EVEN):
                    try:
                        computed.add(candidate.quantize(scale, rounding=rounding))
                    except InvalidOperation:
                        continue
            quantized_set = frozenset(computed)
            self._by_places[key] = quantized_set
        return value in quantized_set

    def supports(self, raw: str, value: Decimal, unit: str | None = None) -> bool:
        if value in self._exact or self._matches_pool("base", self._items, raw, value):
            return True
        if unit == "%":
            if value in self._exact_pct or self._matches_pool("pct", self._scaled_pct, raw, value):
                return True
        elif unit == "bps":
            if value in self._exact_bps or self._matches_pool("bps", self._scaled_bps, raw, value):
                return True
        elif unit == "k":
            if value in self._exact_k or self._matches_pool("k", self._scaled_k, raw, value):
                return True
        elif unit == "m":
            if value in self._exact_m or self._matches_pool("m", self._scaled_m, raw, value):
                return True
        elif unit == "b":
            if value in self._exact_b or self._matches_pool("b", self._scaled_b, raw, value):
                return True
        return False


def _supported(
    raw: str,
    value: Decimal,
    allowed: Iterable[Decimal] | _AllowedLedger,
    unit: str | None = None,
) -> bool:
    """允许账本里有没有这个数（允许四舍五入及带单位尾缀的合法百分数/基点换算）。"""
    if isinstance(allowed, _AllowedLedger):
        return allowed.supports(raw, value, unit=unit)
    return _AllowedLedger(allowed).supports(raw, value, unit=unit)


def _audit_text(
    *,
    text: str,
    allowed: Sequence[Decimal] | _AllowedLedger,
    location: Literal["summary", "digest"],
    where: str,
) -> list[NumberFinding]:
    findings: list[NumberFinding] = []
    for raw, value, unit in _numbers_with_unit(text):
        if _supported(raw, value, allowed, unit=unit):
            continue
        findings.append(
            NumberFinding(
                location=location,
                number=raw,
                severity="warning" if _is_price_like(raw, value, unit=unit) else "info",
                where=where,
            )
        )
    return findings


def _digest_texts(digest: Any) -> list[str]:
    if not isinstance(digest, Mapping):
        return []
    texts: list[str] = []
    for key, value in digest.items():
        label = str(key)
        if isinstance(value, str) and value.strip():
            texts.append(f"{label}：{value}")
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            for item in value:
                if isinstance(item, str) and item.strip():
                    texts.append(f"{label}：{item}")
    return texts


def audit_report_numbers(
    *,
    payload: Mapping[str, Any],
    source_text: str,
    structured_levels: Any = None,
    language: str = "zh-CN",
) -> list[NumberFinding]:
    """审摘要与四章正文；返回至多 `_MAX_FINDINGS` 条（同一处同一数字只留一条）。"""
    if not source_text.strip():
        return []
    allowed = _AllowedLedger(allowed_numbers(source_text, structured_levels))
    english = normalize_output_language(language) == "en-US"
    where_labels = (
        {
            "summary": "Analysis conclusion",
            "digest": "Report body",
        }
        if english
        else {
            "summary": "分析结论",
            "digest": "报告正文",
        }
    )
    findings: list[NumberFinding] = []

    thesis = payload.get("report_summary_thesis")
    if isinstance(thesis, str) and thesis.strip():
        findings.extend(
            _audit_text(
                text=thesis,
                allowed=allowed,
                location="summary",
                where=where_labels["summary"],
            )
        )
    for text in _digest_texts(payload.get("report_digest")):
        findings.extend(
            _audit_text(
                text=text,
                allowed=allowed,
                location="digest",
                where=where_labels["digest"],
            )
        )

    unique: list[NumberFinding] = []
    seen: set[tuple[str, str, str]] = set()
    for finding in findings:
        key = (finding.location, finding.number, finding.where)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
        if len(unique) >= _MAX_FINDINGS:
            break
    return unique
