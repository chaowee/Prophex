"""Chat 的压缩与裁剪。

压缩是**事件日志上的动作**，不是对 provider 消息列表的旁路改写：

1. **先裁剪**：超预算的工具结果替换成“首尾保留 + 标记”的短版本，追加
   `tool/result_pruned`（原文事件保留，投影从此用短版）。保留区之外的先裁；
   保留区本身仍然超预算时，才动保留区里最大的结果——否则“最近一次大输出”
   会永远无法收敛。
2. **再摘要**：把最老的一段完整 turn 交给摘要器，追加 `compaction/summary`
   （摘要 + `shadowed_seqs` + 引用报告 ID 清单）。摘要输入按 turn 分组并有
   明确预算，不把整段历史一次性塞进摘要请求。
3. **累积检查点**：下一次摘要把仍有效的旧摘要正文一起交给摘要器，并把旧摘要的
   seq 收进新的 `shadowed_seqs`。长会话因此不会在第二次压缩后忘记最早的目标、
   约束与报告 ID。

模型历史由 `ChatSessionStore.project_model_history` 按 `shadowed_seqs` 投影，
**绝不能用摘要事件的 seq 当边界**——摘要追加在日志末尾，用 seq 截断会把当前问题
和保留区一起吞掉。system prompt 由 agent loop 每步重建，压缩服务在返回时显式保留。

token 估算按语言分档：CJK 约 1 字/token，其余按 3 字符/token（偏保守）。旧的
“中英混合都按 3 字符/token”对中文是低估，方向不安全；这里按真实风险修正。
不做 usage 递推。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence

from prophex_gateway.localization import localize
from prophex_gateway.models.chat import ChatCompactionSse
from prophex_gateway.services.chat.compaction_prompts import (
    collect_reference_ids as _reference_ids,
)
from prophex_gateway.services.chat.compaction_prompts import (
    event_transcript as _event_transcript,
)
from prophex_gateway.services.chat.compaction_prompts import (
    prompt_labels as _prompt_labels,
)
from prophex_gateway.services.chat.compaction_prompts import (
    summary_instructions as _summary_instructions,
)
from prophex_gateway.services.chat.contracts import ChatStreamClient, ChatSummarizer
from prophex_gateway.services.chat.event_view import (
    active_summary_events,
    attachment_ids,
    shadowed_event_seqs,
    superseded_event_seqs,
    superseded_user_message_seqs,
)
from prophex_gateway.services.chat.formatting import as_int, as_str_list
from prophex_gateway.services.chat.provider import ChatProviderError, ChatStreamCancelled
from prophex_gateway.services.chat.retry_policy import RETRYABLE_PROVIDER_CODES, next_retry
from prophex_gateway.services.chat.session_store import ChatEventRecord, ChatSessionStore
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.llm_retry import wait_retry_backoff
from prophex_gateway.services.infra.protocols import ChatEventView
from prophex_gateway.services.infra.provider_catalog import (
    DEEPSEEK_VISION_MODELS,
    context_window_for,
)

THRESHOLD_RATIO = 0.8
RETAIN_RATIO = 0.16
#: 摘要请求自己的输入预算（占模型窗口的比例）。摘要模型与 chat 同窗口；留出输出空间。
SUMMARY_INPUT_RATIO = 0.6
#: 一次 prepare 里最多做几轮“裁剪→摘要”。这是压缩的收敛上限，不是 turn 的步数上限；
#: 超过仍超窗就如实让 provider 的上下文错误说话，不假装压缩成功。
MAX_COMPACTION_PASSES = 3
#: 裁剪候选的最短长度：更短的结果裁了省不出多少，不值得动日志。
PRUNE_MIN_CHARS = 8192
PRUNE_HEAD_CHARS = 4096
PRUNE_TAIL_CHARS = 1024
#: 每条消息的固定开销估算（role/框架 token）。
_MESSAGE_OVERHEAD_TOKENS = 8


_CJK_RE = re.compile(r"[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\u3040-\u30FF\uAC00-\uD7AF]")


def estimate_text_tokens(text: str) -> int:
    """文本 token 保守估算：CJK 约 1 字/token，其余 3 字符/token。"""
    if not text:
        return 0
    if text.isascii():
        return (len(text) + 2) // 3
    cjk = len(_CJK_RE.findall(text))
    return cjk + (len(text) - cjk + 2) // 3


_IMAGE_PART_TOKEN_ESTIMATE = 1600


def estimate_tokens(messages: list[dict[str, object]]) -> int:
    """消息列表的 token 保守估算（文本 + 多模态图文分片 + tool_calls + 每条固定开销）。"""
    total = 0
    for message in messages:
        total += _MESSAGE_OVERHEAD_TOKENS
        content = message.get("content")
        if isinstance(content, str):
            total += estimate_text_tokens(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                part_type = part.get("type")
                if part_type == "text":
                    text_val = part.get("text")
                    if isinstance(text_val, str):
                        total += estimate_text_tokens(text_val)
                elif part_type == "image_url":
                    total += _IMAGE_PART_TOKEN_ESTIMATE
        tool_calls = message.get("tool_calls")
        if tool_calls is not None:
            total += estimate_text_tokens(json.dumps(tool_calls, ensure_ascii=False))
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            total += estimate_text_tokens(reasoning)
    return total


class ChatModelSummarizer:
    """`ChatSummarizer` 的实现：一次无工具的流式补全，只收正文。"""

    def __init__(
        self,
        chat_client: ChatStreamClient,
        credential_resolver: Callable[[], tuple[str, str] | None],
        *,
        stream_idle_timeout_resolver: Callable[[], float] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._chat_client = chat_client
        self._credential_resolver = credential_resolver
        self._stream_idle_timeout_resolver = stream_idle_timeout_resolver
        self._clock = clock

    def summarize(
        self,
        prompt: str,
        *,
        model: str,
        should_stop: Callable[[], bool] | None = None,
    ) -> str:
        credentials = self._credential_resolver()
        if credentials is None:
            raise ChatProviderError("api_key_missing")
        base_url, api_key = credentials
        stop_check = should_stop or (lambda: False)
        idle_timeout = (
            max(10.0, float(self._stream_idle_timeout_resolver()))
            if self._stream_idle_timeout_resolver is not None
            else 300.0
        )
        retry_count = 0
        while True:
            try:
                result = self._chat_client.stream_chat(
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    tools=None,
                    max_tokens=8192,
                    thinking_enabled=False,
                    reasoning_effort=None,
                    stream_idle_timeout_seconds=idle_timeout,
                    should_stop=stop_check,
                    on_thinking_delta=lambda text: None,
                    on_text_delta=lambda text: None,
                )
                break
            except ChatProviderError as exc:
                retry = next_retry(retry_count) if exc.code in RETRYABLE_PROVIDER_CODES else None
                if retry is None:
                    raise
                retry_count += 1
                if (
                    wait_retry_backoff(
                        retry.delay_seconds,
                        cancel_check=stop_check,
                        clock=self._clock,
                    )
                    == "cancelled"
                ):
                    raise ChatStreamCancelled() from None
        if not result.text.strip():
            raise ChatProviderError(
                "empty_summary", "摘要模型返回了空文本", message_key="chat_empty_summary"
            )
        return result.text


class ChatCompactionService:
    """`ChatCompactionStep` 的实现。动作全部落在事件日志上，消息从投影现读。"""

    def __init__(self, *, store: ChatSessionStore, summarizer: ChatSummarizer) -> None:
        self._store = store
        self._summarizer = summarizer

    def prepare_messages(
        self,
        session_id: str,
        messages: list[dict[str, object]],
        *,
        model: str,
        reserved_output_tokens: int,
        web_enabled: bool = False,
        extra_input_tokens: int = 0,
        should_stop: Callable[[], bool] | None = None,
        language: str | None = None,
        thinking_enabled: bool = False,
    ) -> tuple[list[dict[str, object]], ChatCompactionSse | None]:
        system_message = messages[0] if messages and messages[0].get("role") == "system" else None
        threshold = self._threshold_tokens(model, reserved_output_tokens)
        estimate = estimate_tokens(messages) + extra_input_tokens
        if estimate <= threshold:
            return messages, None

        last_sse: ChatCompactionSse | None = None
        for _ in range(MAX_COMPACTION_PASSES):
            events = self._store.list_events(session_id)
            retain_start_seq = self._align_retain_start(
                events, self._retain_start_seq(events, model)
            )
            self._prune_oversized_results(
                session_id, events, retain_start_seq, estimate - threshold, language=language
            )
            events = self._store.list_events(session_id)
            candidate = _with_system(
                system_message,
                self._model_history(
                    session_id, model, thinking_enabled=thinking_enabled, language=language
                ),
            )
            estimate = estimate_tokens(candidate) + extra_input_tokens
            if estimate <= threshold:
                return candidate, last_sse
            projection, sse = self._summarize_oldest(
                session_id,
                events,
                retain_start_seq,
                model,
                web_enabled,
                estimate,
                should_stop,
                language,
                thinking_enabled,
            )
            if sse is None:
                return _with_system(system_message, projection), last_sse
            last_sse = sse
            post_summary = _with_system(system_message, projection)
            estimate = estimate_tokens(post_summary) + extra_input_tokens
            if estimate <= threshold:
                return post_summary, last_sse
        return (
            _with_system(
                system_message,
                self._model_history(
                    session_id, model, thinking_enabled=thinking_enabled, language=language
                ),
            ),
            last_sse,
        )

    # --- 内部 ---

    def _model_history(
        self,
        session_id: str,
        model: str,
        *,
        thinking_enabled: bool = False,
        language: str | None = None,
    ) -> list[dict[str, object]]:
        """压缩估算与回退都用**当前模型**能读的投影（图片对文本模型是占位）。"""
        return self._store.project_model_history(
            session_id,
            supports_vision=model in DEEPSEEK_VISION_MODELS,
            thinking_enabled=thinking_enabled,
            language=language,
        )

    @staticmethod
    def _threshold_tokens(model: str, reserved_output_tokens: int) -> int:
        return int(context_window_for(model) * THRESHOLD_RATIO) - reserved_output_tokens

    def _retain_start_seq(self, events: list[ChatEventRecord], model: str) -> int:
        """保留区从哪条事件开始：在未被遮挡/取代的有效内容事件里从最新往回攒满 `RETAIN_RATIO`。"""
        budget_tokens = int(context_window_for(model) * RETAIN_RATIO)
        supports_vision = model in DEEPSEEK_VISION_MODELS
        pruned_content = _pruned_content_map(events)
        shadowed = shadowed_event_seqs(events)
        superseded = superseded_event_seqs(events)
        accumulated = 0
        retained_start: int | None = None
        for event in reversed(events):
            if (
                not event.payload_ok
                or event.type not in _CONTENT_EVENTS
                or event.seq in shadowed
                or event.seq in superseded
            ):
                continue
            accumulated += _event_tokens(event, pruned_content, supports_vision=supports_vision)
            retained_start = event.seq
            if accumulated >= budget_tokens:
                break
        return retained_start if retained_start is not None else 0

    @staticmethod
    def _align_retain_start(events: list[ChatEventRecord], retain_start_seq: int) -> int:
        """保留区不能吞掉当前问题，也不能拆散同一 step 的并行工具批次或截出无头早期轮次。"""
        shadowed = shadowed_event_seqs(events)
        superseded = superseded_event_seqs(events)
        superseded_users = superseded_user_message_seqs(events)
        user_seqs = [
            event.seq
            for event in events
            if event.type == "user/message"
            and event.payload_ok
            and event.seq not in shadowed
            and event.seq not in superseded_users
        ]
        last_user_seq = user_seqs[-1] if user_seqs else 0
        if last_user_seq and retain_start_seq > last_user_seq:
            retain_start_seq = last_user_seq

        step_bounds: dict[tuple[str, int], tuple[int, int]] = {}
        call_step: dict[str, tuple[str, int]] = {}
        call_seqs: dict[str, int] = {}
        spans: list[tuple[int, int]] = []
        current_turn_id = ""
        for event in events:
            if not event.payload_ok:
                continue
            if event.type == "turn/start":
                current_turn_id = str(event.payload.get("turn_id") or "")
                continue
            if event.seq in shadowed or event.seq in superseded:
                continue
            if event.type in {"step/start", "assistant/step"}:
                step = as_int(event.payload.get("step"))
                if step:
                    key = (current_turn_id, step)
                    low, high = step_bounds.get(key, (event.seq, event.seq))
                    step_bounds[key] = (min(low, event.seq), max(high, event.seq))
            elif event.type == "tool/call":
                call_id = str(event.payload.get("call_id") or "")
                step = as_int(event.payload.get("step"))
                if call_id:
                    call_seqs[call_id] = event.seq
                if step:
                    key = (current_turn_id, step)
                    low, high = step_bounds.get(key, (event.seq, event.seq))
                    step_bounds[key] = (min(low, event.seq), max(high, event.seq))
                    if call_id:
                        call_step[call_id] = key
            elif event.type == "tool/result":
                call_id = str(event.payload.get("call_id") or "")
                if not call_id:
                    continue
                call_seq = call_seqs.get(call_id)
                if call_seq is not None:
                    spans.append((call_seq, event.seq))
                step_key = call_step.get(call_id)
                if step_key is not None and step_key in step_bounds:
                    low, high = step_bounds[step_key]
                    step_bounds[step_key] = (low, max(high, event.seq))
        spans.extend(step_bounds.values())

        changed = True
        while changed:
            changed = False
            for span_start, span_end in spans:
                if span_start < retain_start_seq <= span_end:
                    retain_start_seq = span_start
                    changed = True

        for index in range(len(user_seqs) - 1):
            if user_seqs[index] < retain_start_seq < user_seqs[index + 1]:
                # 第 0 轮若退回 user_seqs[0] 会使可摘要区变空；收进下一轮起点可完整摘要第 0 轮且避免无头残轮。
                retain_start_seq = user_seqs[index + 1] if index == 0 else user_seqs[index]
                break
        return retain_start_seq

    def _prunable(
        self,
        events: list[ChatEventRecord],
        retain_start_seq: int,
        *,
        language: str | None = None,
    ) -> list[ChatEventRecord]:
        """可裁剪的工具结果：未被摘要遮挡、未被重试取代、足够长；保留区外的优先。

        已经裁过的（存在指向它的 `tool/result_pruned`）不再是候选：再裁只会重复记账——
        追加一条内容相同的裁剪事件，却把同一份 savings 再扣一遍预算。"""
        shadowed = shadowed_event_seqs(events)
        superseded = superseded_event_seqs(events)
        pruned_seqs = set(_pruned_content_map(events))
        candidates = [
            event
            for event in events
            if event.type == "tool/result"
            and event.seq not in shadowed
            and event.seq not in superseded
            and event.seq not in pruned_seqs
            and len(str(event.payload.get("content") or "")) >= PRUNE_MIN_CHARS
        ]

        def savings(event: ChatEventRecord) -> int:
            original = str(event.payload.get("content") or "")
            return estimate_text_tokens(original) - estimate_text_tokens(
                _pruned_content(original, language=language)
            )

        candidates.sort(key=lambda event: (event.seq >= retain_start_seq, -savings(event)))
        return candidates

    def _prune_oversized_results(
        self,
        session_id: str,
        events: list[ChatEventRecord],
        retain_start_seq: int,
        needed_tokens: int,
        *,
        language: str | None = None,
    ) -> None:
        if needed_tokens <= 0:
            return
        for event in self._prunable(events, retain_start_seq, language=language):
            original = str(event.payload.get("content") or "")
            replacement = _pruned_content(original, language=language)
            if replacement == original:
                continue
            self._store.append_event(
                session_id,
                "tool/result_pruned",
                {
                    "original_seq": event.seq,
                    "call_id": str(event.payload.get("call_id") or ""),
                    "content": replacement,
                    "chars_before": len(original),
                    "chars_after": len(replacement),
                },
            )
            needed_tokens -= estimate_text_tokens(original) - estimate_text_tokens(replacement)
            if needed_tokens <= 0:
                return

    def _summarize_oldest(
        self,
        session_id: str,
        events: list[ChatEventRecord],
        retain_start_seq: int,
        model: str,
        web_enabled: bool,
        estimate: int,
        should_stop: Callable[[], bool] | None,
        language: str | None,
        thinking_enabled: bool = False,
    ) -> tuple[list[dict[str, object]], ChatCompactionSse | None]:
        active_summaries = active_summary_events(events)
        previous_shadowed = shadowed_event_seqs(events)
        pruned_content = _pruned_content_map(events)
        region = self._summary_region(
            events,
            retain_start_seq,
            previous_shadowed,
            active_summaries,
            model,
            web_enabled,
            pruned_content,
            language,
        )
        if not region:
            # 没有可摘要的区间却仍然超预算：如实让 provider 的上下文错误说话。
            return (
                self._model_history(
                    session_id, model, thinking_enabled=thinking_enabled, language=language
                ),
                None,
            )

        labels = _prompt_labels(language)
        prompt_parts = [
            _summary_instructions(language),
            labels["state"].format(
                model=model, web=labels["web_on"] if web_enabled else labels["web_off"]
            ),
        ]
        for index, summary in enumerate(active_summaries, start=1):
            prompt_parts.append(
                labels["previous"].format(index=index)
                + f"\n{str(summary.payload.get('summary') or '')}"
            )
        prompt_parts.append(
            labels["header"]
            + "\n"
            + "\n".join(_event_transcript(event, pruned_content, labels) for event in region)
        )
        summary_text = self._summarizer.summarize(
            "\n\n".join(prompt_parts),
            model=model,
            should_stop=should_stop,
        )
        shadowed_seqs = sorted(
            previous_shadowed
            | {summary.seq for summary in active_summaries}
            | {event.seq for event in region}
        )
        summary_seq = self._store.append_event(
            session_id,
            "compaction/summary",
            {
                "summary": summary_text,
                "shadowed_seqs": shadowed_seqs,
                "reference_report_ids": _reference_ids(active_summaries, events, retain_start_seq),
                "token_count": estimate,
                "model": model,
                "web_enabled": web_enabled,
            },
        )
        return (
            self._model_history(
                session_id, model, thinking_enabled=thinking_enabled, language=language
            ),
            ChatCompactionSse(summary_seq=summary_seq, shadowed_count=len(shadowed_seqs)),
        )

    @staticmethod
    def _summary_region(
        events: list[ChatEventRecord],
        retain_start_seq: int,
        shadowed: set[int],
        active_summaries: Sequence[ChatEventView],
        model: str,
        web_enabled: bool,
        pruned_content: dict[int, str],
        language: str | None,
    ) -> list[ChatEventRecord]:
        """选最老的一段完整 turn，长度受摘要请求自己的输入预算约束。

        摘要输入不是“整个旧区间”：旧历史可能比模型窗口还大。这里从最老的 turn
        开始按预算装，装不下就停在 turn 边界；下一轮压缩会继续摘要剩下的部分。
        单条超大 user/assistant 消息仍可能独自超预算——那是坏输入，让摘要请求
        如实失败，不静默截断。
        """
        labels = _prompt_labels(language)
        overhead = estimate_text_tokens(
            "\n\n".join(
                [
                    _summary_instructions(language),
                    labels["state"].format(
                        model=model, web=labels["web_on"] if web_enabled else labels["web_off"]
                    ),
                    *[
                        labels["previous"].format(index=index)
                        + f"\n{str(summary.payload.get('summary') or '')}"
                        for index, summary in enumerate(active_summaries, start=1)
                    ],
                ]
            )
        )
        budget = int(context_window_for(model) * SUMMARY_INPUT_RATIO)
        supports_vision = model in DEEPSEEK_VISION_MODELS
        superseded = superseded_event_seqs(events)
        selected: list[ChatEventRecord] = []
        pending_turn: list[ChatEventRecord] = []
        used = overhead
        for event in events:
            if event.seq >= retain_start_seq:
                break
            if not event.payload_ok or event.seq in shadowed or event.seq in superseded:
                continue
            if event.type not in _CONTENT_EVENTS:
                continue
            if event.type == "user/message" and pending_turn:
                # 一个新 turn：先看装不装得下；装不下就停在上一轮的边界。
                turn_tokens = sum(
                    _event_tokens(item, pruned_content, supports_vision=supports_vision)
                    for item in pending_turn
                )
                if selected and used + turn_tokens > budget:
                    break
                selected.extend(pending_turn)
                used += turn_tokens
                pending_turn = []
            pending_turn.append(event)
        if pending_turn:
            turn_tokens = sum(
                _event_tokens(item, pruned_content, supports_vision=supports_vision)
                for item in pending_turn
            )
            if not selected or used + turn_tokens <= budget:
                selected.extend(pending_turn)
        return selected


_CONTENT_EVENTS = frozenset(
    {
        "user/message",
        "reference/report",
        "assistant/thinking",
        "assistant/step",
        "assistant/message",
        "tool/call",
        "tool/result",
    }
)


def _with_system(
    system_message: dict[str, object] | None, projection: list[dict[str, object]]
) -> list[dict[str, object]]:
    """压缩后的请求仍然带 system：压缩只改历史，不改只读/工具/出处等系统契约。"""
    return ([system_message] if system_message is not None else []) + projection


def _pruned_content(original: str, *, language: str | None = None) -> str:
    """工具结果裁剪：保留首尾，中间给按会话语言本地化的可读标记；不把整条证据删成一句话。"""
    if len(original) <= PRUNE_MIN_CHARS:
        return original
    marker = localize("chat.compaction.pruned_marker", language, chars=len(original))
    return original[:PRUNE_HEAD_CHARS] + marker + original[-PRUNE_TAIL_CHARS:]


def _pruned_content_map(events: list[ChatEventRecord]) -> dict[int, str]:
    result: dict[int, str] = {}
    for event in events:
        if event.type != "tool/result_pruned":
            continue
        original_seq = event.payload.get("original_seq")
        if isinstance(original_seq, int) and not isinstance(original_seq, bool):
            result[original_seq] = str(event.payload.get("content") or "")
    return result


def _event_tokens(
    event: ChatEventRecord,
    pruned_content: dict[int, str],
    *,
    supports_vision: bool = False,
) -> int:
    if event.type == "tool/call":
        return estimate_text_tokens(str(event.payload.get("arguments") or ""))
    if event.type == "tool/result":
        content = pruned_content.get(event.seq, str(event.payload.get("content") or ""))
        return estimate_text_tokens(content)
    if event.type in {"assistant/message", "assistant/thinking", "assistant/step"}:
        tokens = estimate_text_tokens(str(event.payload.get("text") or ""))
        thinking = event.payload.get("thinking")
        if isinstance(thinking, str) and thinking:
            tokens += estimate_text_tokens(thinking)
        return tokens
    if event.type == "user/message":
        tokens = estimate_text_tokens(str(event.payload.get("content") or ""))
        if supports_vision:
            image_count = len(attachment_ids(event.payload)) or len(
                as_str_list(event.payload.get("attachment_ids"))
            )
            tokens += image_count * _IMAGE_PART_TOKEN_ESTIMATE
        return tokens
    if event.type == "reference/report":
        return estimate_text_tokens(json.dumps(event.payload, ensure_ascii=False))
    return 0
