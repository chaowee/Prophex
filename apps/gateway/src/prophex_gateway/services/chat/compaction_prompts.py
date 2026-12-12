"""Chat 压缩摘要的提示词模板、事件转写与引用报告归集辅助。

从 `compaction.py` 拆出纯文本模板与转写逻辑，使压缩编排与窗口边界计算保持紧凑。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.chat.session_store import ChatEventRecord
from prophex_gateway.services.infra.protocols import ChatEventView

#: 摘要要保留的要素清单，按会话语言输出；生成落库后不再重译。
_SUMMARY_INSTRUCTIONS: dict[str, str] = {
    "zh-CN": (
        "请把下面的早期对话压缩成一段摘要，供后续对话作为唯一上下文继续。\n"
        "如果提供了上一份累积摘要，先把其中的事实合并进来：保留仍为真的目标、约束与决定，\n"
        "丢弃已经过期的内容；不要简单丢弃旧摘要。必须保留：\n"
        "1. 用户的目标、约束与已确认的决定；\n"
        "2. 用户声明的最新持仓事实（标的、方向、持仓均价、剩余仓位/分批减仓记录、当前最新止损与已执行动作；若发生修改，丢弃旧止损并以最新一轮为准）；\n"
        "3. 当前会话模型与联网状态；\n"
        "4. 被引用的报告 ID 清单（一字不差地列出）；\n"
        "5. 关键工具发现及其 as_of/来源；\n"
        "6. 尚未解决的问题。\n"
        "不得新增任何事实；对话里没有的就不要写。直接输出摘要正文，不要开场白。"
    ),
    "en-US": (
        "Compress the early conversation below into one summary; the conversation continues "
        "from it as the sole context.\n"
        "If a previous cumulative summary is provided, first merge its facts in: keep goals, "
        "constraints and decisions that still hold, drop what has expired; do not simply "
        "discard the old summary. You must keep:\n"
        "1. The user's goals, constraints and confirmed decisions;\n"
        "2. The user's latest stated open-position facts (symbol, direction, average entry, remaining size / partial exits, current active stop loss and executed actions; discard superseded stops and keep only the latest);\n"
        "3. The session's model and web-access state;\n"
        "4. The list of referenced report IDs (verbatim);\n"
        "5. Key tool findings with their as_of/source;\n"
        "6. Unresolved questions.\n"
        "Do not add any facts; do not write anything absent from the conversation. Output "
        "only the summary text, without any preamble."
    ),
}

_SUMMARY_PROMPT_LABELS: dict[str, dict[str, str]] = {
    "zh-CN": {
        "state": "【当前会话状态】模型：{model}；联网：{web}。",
        "web_on": "开",
        "web_off": "关",
        "previous": "【上一份累积摘要 {index}】",
        "header": "【本次新增早期对话】",
        "user": "[用户] {content}",
        "reference": "[引用报告 {report_id}（{reason}）]",
        "reference_ok": "有快照",
        "tool_call": "[调用工具 {name} 参数 {arguments}]",
        "tool_result": "[工具结果 {call_id}{note} {content}]",
        "assistant": "[助手] {text}",
        "step": "[助手步骤] {text}",
        "thinking": "[助手思考] {text}",
        "pruned": "（已裁剪）",
    },
    "en-US": {
        "state": "[Session state] model: {model}; web: {web}.",
        "web_on": "on",
        "web_off": "off",
        "previous": "[Previous cumulative summary {index}]",
        "header": "[Early conversation to summarize]",
        "user": "[user] {content}",
        "reference": "[referenced report {report_id} ({reason})]",
        "reference_ok": "snapshot available",
        "tool_call": "[tool call {name} arguments {arguments}]",
        "tool_result": "[tool result {call_id}{note} {content}]",
        "assistant": "[assistant] {text}",
        "step": "[assistant step] {text}",
        "thinking": "[assistant thinking] {text}",
        "pruned": " (pruned)",
    },
}


def summary_instructions(language: str | None) -> str:
    return _SUMMARY_INSTRUCTIONS[normalize_output_language(language)]


def prompt_labels(language: str | None) -> dict[str, str]:
    return _SUMMARY_PROMPT_LABELS[normalize_output_language(language)]


def summarize_short(text: str, limit: int = 300) -> str:
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else collapsed[:limit] + "…"


def event_transcript(
    event: ChatEventRecord, pruned_content: dict[int, str], labels: dict[str, str]
) -> str:
    """摘要提示词里的一条原文行：角色 + 紧凑内容（引用报告带 ID，工具带名字与结论）。"""
    if event.type == "user/message":
        return labels["user"].format(content=event.payload.get("content") or "")
    if event.type == "reference/report":
        return labels["reference"].format(
            report_id=event.payload.get("report_id"),
            reason=event.payload.get("unavailable_reason") or labels["reference_ok"],
        )
    if event.type == "tool/call":
        return labels["tool_call"].format(
            name=event.payload.get("name"),
            arguments=summarize_short(str(event.payload.get("arguments") or "")),
        )
    if event.type == "tool/result":
        content = pruned_content.get(event.seq, str(event.payload.get("content") or ""))
        note = labels["pruned"] if event.seq in pruned_content else ""
        return labels["tool_result"].format(
            call_id=event.payload.get("call_id"),
            note=note,
            content=summarize_short(content),
        )
    if event.type == "assistant/message":
        return labels["assistant"].format(text=event.payload.get("text") or "")
    if event.type == "assistant/step":
        return labels["step"].format(text=event.payload.get("text") or "")
    if event.type == "assistant/thinking":
        return labels["thinking"].format(text=summarize_short(str(event.payload.get("text") or "")))
    return ""


def collect_reference_ids(
    active_summaries: Sequence[ChatEventView],
    events: list[ChatEventRecord],
    retain_start_seq: int,
) -> list[str]:
    ids: set[str] = set()
    for summary in active_summaries:
        raw = summary.payload.get("reference_report_ids")
        if isinstance(raw, list):
            ids.update(item for item in raw if isinstance(item, str) and item)
    for event in events:
        if event.type == "reference/report" and event.seq < retain_start_seq:
            report_id = event.payload.get("report_id")
            if isinstance(report_id, str) and report_id:
                ids.add(report_id)
    return sorted(ids)
