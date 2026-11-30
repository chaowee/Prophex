"""Chat 上下文容量：provider 报的 prompt 用量 + 当前投影的启发式增量。

这不是计费记录，也不驱动压缩决策；压缩仍读 `compaction.prepare_messages` 的估算。
数字口径：

- 总量/百分比：最近一次 `assistant/step` / `assistant/message` 的 `prompt_tokens`
  除以模型 context_window；`prompt_tokens` 已含 cache hit/miss，不重复相加。
- 增量：当前 system/tools/messages 估算减去那次 usage 所在请求的估算；只用来把
  “上一条回答之后新增的消息”带上，仍然标 `provider+delta`。
- 分类：system / tools / messages / other 都是启发式；other 是 provider 总量减去前三类
  的残差（压缩摘要、附件、引用块与估算误差都落在这里），不冒充精确归属。
- 缓存命中：会话内所有带 usage 的调用累计 hit / (hit+miss)；没有 hit/miss 字段就不显示。
- 模型切换：锚点 turn 的模型与当前模型不一致时返回 None，等新 turn 的 usage 再显示。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.chat import (
    ChatContextBreakdown,
    ChatContextMeasured,
    ChatContextSse,
    ChatContextUsage,
    ChatRunParams,
    ChatSessionModel,
)
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.services.chat.compaction import (
    THRESHOLD_RATIO,
    estimate_text_tokens,
    estimate_tokens,
)
from prophex_gateway.services.chat.contracts import (
    ChatSettingsSource,
    ChatSystemPromptSource,
    ChatToolExecutor,
)
from prophex_gateway.services.chat.event_view import superseded_turn_ids
from prophex_gateway.services.chat.projection import build_model_projection
from prophex_gateway.services.chat.request_snapshot import compose_turn_system_prompt
from prophex_gateway.services.chat.session_store import ChatEventRecord, ChatSessionStore
from prophex_gateway.services.infra.provider_catalog import context_window_for


def context_usage_for_session(
    *,
    store: ChatSessionStore,
    session: ChatSessionModel,
    settings_source: ChatSettingsSource,
    prompt_source: ChatSystemPromptSource,
    tool_executor: ChatToolExecutor,
    language: str | None = None,
) -> ChatContextUsage | None:
    """一次会话的容量块；模型不可用/无 usage 时 None（前端隐藏）。"""
    try:
        params = settings_source.resolve_run_params(session.model)
    except (ValueError, KeyError, RuntimeError):
        return None
    return context_usage_for_params(
        store=store,
        session_id=session.session_id,
        params=params,
        web_enabled=session.web_enabled,
        prompt_source=prompt_source,
        tool_executor=tool_executor,
        language=language,
    )


def context_usage_for_params(
    *,
    store: ChatSessionStore,
    session_id: str,
    params: ChatRunParams,
    web_enabled: bool,
    prompt_source: ChatSystemPromptSource,
    tool_executor: ChatToolExecutor,
    language: str | None = None,
    workspace_symbol: str | None = None,
    workspace_timeframe: str | None = None,
) -> ChatContextUsage | None:
    events = store.list_events(session_id)
    resolved_language = normalize_output_language(language)
    ws_symbol, ws_timeframe = workspace_symbol, workspace_timeframe
    if ws_symbol is None and ws_timeframe is None:
        ws_symbol, ws_timeframe = _latest_workspace_view(events)
    system_prompt = compose_turn_system_prompt(
        prompt_source.system_prompt(web_enabled=web_enabled, language=resolved_language),
        language=resolved_language,
        workspace_symbol=ws_symbol,
        workspace_timeframe=ws_timeframe,
    )
    measured_event = _latest_usage_event(events)
    anchor_urls: Mapping[str, str] = {}
    if measured_event is not None and params.supports_vision:
        anchor_events = [event for event in events if event.seq < measured_event.seq]
        anchor_urls = store.attachment_data_urls_for_events(
            session_id, anchor_events, supports_vision=params.supports_vision
        )
    return build_context_usage(
        events=events,
        params=params,
        system_prompt=system_prompt,
        tools=tool_executor.tool_schemas(web_enabled=web_enabled),
        messages=store.project_model_history(
            session_id,
            supports_vision=params.supports_vision,
            thinking_enabled=params.thinking_enabled,
        ),
        attachment_data_urls=anchor_urls,
    )


def context_sse_for_params(
    *,
    store: ChatSessionStore,
    session_id: str,
    params: ChatRunParams,
    web_enabled: bool,
    prompt_source: ChatSystemPromptSource,
    tool_executor: ChatToolExecutor,
    language: str | None = None,
    workspace_symbol: str | None = None,
    workspace_timeframe: str | None = None,
) -> ChatContextSse | None:
    """容量显示不能反过来打断 turn：任何失败都静默成 None。"""
    try:
        context = context_usage_for_params(
            store=store,
            session_id=session_id,
            params=params,
            web_enabled=web_enabled,
            prompt_source=prompt_source,
            tool_executor=tool_executor,
            language=language,
            workspace_symbol=workspace_symbol,
            workspace_timeframe=workspace_timeframe,
        )
    except Exception:
        return None
    return None if context is None else ChatContextSse(**context.model_dump())


def build_context_usage(
    *,
    events: Sequence[ChatEventRecord],
    params: ChatRunParams,
    system_prompt: str,
    tools: Sequence[Mapping[str, object]],
    messages: Sequence[dict[str, object]],
    attachment_data_urls: Mapping[str, str] | None = None,
) -> ChatContextUsage | None:
    """有 provider usage 才返回容量块；新会话/首轮未完成时返回 None（前端隐藏）。"""
    measured_event = _latest_usage_event(events)
    if measured_event is None:
        return None
    usage = measured_event.payload.get("usage")
    usage = usage if isinstance(usage, Mapping) else {}
    prompt_tokens = _int(usage.get("prompt_tokens"))
    if prompt_tokens is None or prompt_tokens <= 0:
        return None

    system_tokens = estimate_text_tokens(system_prompt)
    tools_tokens = estimate_text_tokens(json.dumps(list(tools), ensure_ascii=False))
    message_tokens = estimate_tokens(list(messages))
    anchor_prompt, anchor_tools, anchor_model, anchor_thinking = _anchor_request(
        events, measured_event
    )
    anchor_messages = build_model_projection(
        [event for event in events if event.seq < measured_event.seq],
        supports_vision=params.supports_vision,
        attachment_data_urls=attachment_data_urls,
        thinking_enabled=(
            anchor_thinking if anchor_thinking is not None else params.thinking_enabled
        ),
    )
    # 模型切换后旧请求的 prompt 用量不能拿新模型的窗口解释；等新 turn 产生 usage 再显示。
    if anchor_model is not None and normalize_model_id(anchor_model) != normalize_model_id(
        params.model
    ):
        return None
    current_estimate = system_tokens + tools_tokens + message_tokens
    # 锚点请求自己的 system/tools 可能来自上一次联网开关；拿当前值当分母会把这段差异吃掉。
    anchor_estimate = (
        (estimate_text_tokens(anchor_prompt) if anchor_prompt is not None else system_tokens)
        + (
            estimate_text_tokens(json.dumps(anchor_tools, ensure_ascii=False))
            if anchor_tools is not None
            else tools_tokens
        )
        + estimate_tokens(anchor_messages)
    )
    # provider 样本 + 当前请求估算 - usage 所在请求的估算；不把 provider 数字当计费。
    projected = max(0, prompt_tokens + current_estimate - anchor_estimate)
    breakdown_other = max(0, projected - current_estimate)
    window = context_window_for(params.model)
    return ChatContextUsage(
        model=params.model,
        context_window=window,
        max_output_tokens=params.max_tokens,
        projection_threshold_tokens=max(0, int(window * THRESHOLD_RATIO) - params.max_tokens),
        projected_tokens=projected,
        percent=min(100, round(projected / window * 100)),
        breakdown=ChatContextBreakdown(
            system_tokens=system_tokens,
            tools_tokens=tools_tokens,
            message_tokens=message_tokens,
            other_tokens=breakdown_other,
        ),
        cache_hit_pct=_cache_hit_pct(events),
        measured=_measured(measured_event, prompt_tokens),
    )


def _latest_usage_event(events: Sequence[ChatEventRecord]) -> ChatEventRecord | None:
    for event in reversed(events):
        if event.type not in {"assistant/step", "assistant/message"}:
            continue
        usage = event.payload.get("usage")
        if isinstance(usage, Mapping) and _int(usage.get("prompt_tokens")) is not None:
            return event
    return None


def _latest_workspace_view(events: Sequence[ChatEventRecord]) -> tuple[str | None, str | None]:
    superseded = superseded_turn_ids(events)
    for event in reversed(events):
        if event.type != "turn/start" or not event.payload_ok:
            continue
        turn_id = _str(event.payload.get("turn_id"))
        if turn_id is not None and turn_id in superseded:
            continue
        return _str(event.payload.get("workspace_symbol")), _str(
            event.payload.get("workspace_timeframe")
        )
    return None, None


def _anchor_request(
    events: Sequence[ChatEventRecord], measured: ChatEventRecord
) -> tuple[str | None, list[object] | None, str | None, bool | None]:
    """usage 那次请求自己的 model / system prompt / tool schemas / thinking_enabled；旧事件没有快照时返回 None。"""
    turn_id = _str(measured.payload.get("turn_id"))
    if turn_id is None:
        return None, None, None, None
    for event in reversed(events):
        if event.seq >= measured.seq or event.type != "turn/start":
            continue
        if event.payload.get("turn_id") != turn_id:
            continue
        request = event.payload.get("request")
        if not isinstance(request, Mapping):
            return None, None, None, None
        prompt = request.get("prompt")
        tools = request.get("tools")
        req_params = request.get("params")
        prompt_text = prompt.get("text") if isinstance(prompt, Mapping) else None
        schemas = tools.get("schemas") if isinstance(tools, Mapping) else None
        model = request.get("model")
        thinking_val = (
            req_params.get("thinking_enabled") if isinstance(req_params, Mapping) else None
        )
        return (
            prompt_text if isinstance(prompt_text, str) else None,
            schemas if isinstance(schemas, list) else None,
            model if isinstance(model, str) else None,
            thinking_val if isinstance(thinking_val, bool) else None,
        )
    return None, None, None, None


def _measured(event: ChatEventRecord, prompt_tokens: int) -> ChatContextMeasured:
    usage = event.payload.get("usage")
    usage = usage if isinstance(usage, Mapping) else {}
    return ChatContextMeasured(
        seq=event.seq,
        turn_id=_str(event.payload.get("turn_id")),
        step=_int(event.payload.get("step")),
        prompt_tokens=prompt_tokens,
        cache_hit_tokens=_int(usage.get("prompt_cache_hit_tokens")),
        cache_miss_tokens=_int(usage.get("prompt_cache_miss_tokens")),
        completion_tokens=_int(usage.get("completion_tokens")),
        total_tokens=_int(usage.get("total_tokens")),
    )


def _cache_hit_pct(events: Sequence[ChatEventRecord]) -> float | None:
    hit = 0
    total = 0
    for event in events:
        if event.type not in {"assistant/step", "assistant/message"}:
            continue
        usage = event.payload.get("usage")
        if not isinstance(usage, Mapping):
            continue
        event_hit = _int(usage.get("prompt_cache_hit_tokens"))
        event_miss = _int(usage.get("prompt_cache_miss_tokens"))
        if event_hit is None or event_miss is None:
            continue
        hit += event_hit
        total += event_hit + event_miss
    if total == 0:
        return None
    return round(hit / total * 100, 1)


def _int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
