"""Chat 事件/投影共用的小格式化工具。

这些函数只做纯文本形状转换，不碰存储、provider 或 UI；放在一处避免投影模块与
会话存储互相 import 形成环。
"""

from __future__ import annotations

import re

from prophex_gateway.localization import normalize_output_language

_ARGS_SUMMARY_MAX_CHARS = 120
_RESULT_PREVIEW_MAX_CHARS = 400
#: 投影时给"有调用无结果"的工具合成错误结果（设计 §4.2：缺结果不假装成功）。
TOOL_OUTCOME_UNKNOWN_CONTENT = '{"error":{"code":"TOOL_OUTCOME_UNKNOWN"}}'

_REFERENCE_DIRECTION_LABELS: dict[str, dict[str, str]] = {
    "zh-CN": {"long": "偏多", "short": "偏空", "fallback": "观察"},
    "en-US": {"long": "Long", "short": "Short", "fallback": "Watch"},
}

_REFERENCE_TIMEFRAME_LABELS_ZH: dict[str, str] = {
    "15m": "15分",
    "30m": "30分",
    "1h": "1小时",
    "2h": "2小时",
    "4h": "4小时",
    "6h": "6小时",
    "8h": "8小时",
    "12h": "12小时",
    "1d": "1天",
    "3d": "3天",
    "1w": "1周",
}


def format_reference_report_title(report: object, language: str | None = None) -> str:
    """从引用报告快照提取面向界面的紧凑可读标题；显式 `title` 优先，否则按交易对/周期/结论合成。"""
    if not isinstance(report, dict):
        return ""
    explicit = report.get("title")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    lang = normalize_output_language(language)
    symbol = str(report.get("symbol") or "").strip()
    summary = report.get("summary")
    parts: list[str] = []
    if symbol:
        parts.append(symbol)
    if isinstance(summary, dict):
        tf = str(summary.get("primary_timeframe") or "").strip().lower()
        if tf:
            parts.append(_REFERENCE_TIMEFRAME_LABELS_ZH.get(tf, tf) if lang == "zh-CN" else tf)
        raw_dir = str(summary.get("direction") or "").strip().lower()
        dir_map = _REFERENCE_DIRECTION_LABELS[lang]
        dir_label = dir_map.get(raw_dir, dir_map["fallback"])
        conf = str(summary.get("confidence") or "").strip()
        parts.append(f"{dir_label} · {conf}" if conf else dir_label)
    return " · ".join(part for part in parts if part)


def summarize_arguments(arguments: str, limit: int = _ARGS_SUMMARY_MAX_CHARS) -> str:
    """工具参数的一行预览（UI 轨迹与 SSE `tool_start` 共用同一份）。"""
    collapsed = re.sub(r"\s+", " ", arguments or "").strip()
    return collapsed if len(collapsed) <= limit else collapsed[:limit] + "…"


def truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def as_int(value: object, default: int = 0) -> int:
    """事件 payload 里的整数字段：本进程写入时就是 int；别的形状如实按 default 处理。"""
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]
