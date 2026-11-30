import json

from prophex_gateway.models.chat import ChatRunParams
from prophex_gateway.services.chat.compaction import estimate_text_tokens
from prophex_gateway.services.chat.context_usage import build_context_usage
from prophex_gateway.services.chat.session_store import ChatEventRecord


def _event(seq: int, event_type: str, payload: dict[str, object]) -> ChatEventRecord:
    return ChatEventRecord(
        seq=seq, event_id=f"e{seq}", type=event_type, payload=payload, created_at=""
    )


def _params(**overrides: object) -> ChatRunParams:
    base = ChatRunParams(
        model="deepseek-flash",
        base_url="https://api.deepseek.com",
        api_key=None,
        max_tokens=256000,
        thinking_enabled=True,
        reasoning_effort="high",
        supports_vision=True,
    )
    return base.model_copy(update=overrides)


def test_context_usage_uses_provider_prompt_and_session_cache_average() -> None:
    events = [
        _event(1, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"}),
        _event(2, "user/message", {"content": "hello"}),
        _event(
            3,
            "assistant/message",
            {
                "turn_id": "t1",
                "text": "hi",
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 10,
                    "total_tokens": 110,
                    "prompt_cache_hit_tokens": 80,
                    "prompt_cache_miss_tokens": 20,
                },
            },
        ),
    ]
    usage = build_context_usage(
        events=events,
        params=_params(),
        system_prompt="sys",
        tools=[],
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ],
    )

    assert usage is not None
    assert usage.model == "deepseek-flash"
    assert usage.context_window == 1_048_576
    assert usage.max_output_tokens == 256000
    assert usage.measured.prompt_tokens == 100
    assert usage.cache_hit_pct == 80.0
    assert usage.percent == round(usage.projected_tokens / usage.context_window * 100)
    assert set(usage.breakdown.model_dump()) == {
        "system_tokens",
        "tools_tokens",
        "message_tokens",
        "other_tokens",
    }


def test_no_usage_means_no_context_block() -> None:
    events = [
        _event(1, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"}),
        _event(2, "user/message", {"content": "hello"}),
    ]

    assert (
        build_context_usage(
            events=events,
            params=_params(),
            system_prompt="sys",
            tools=[],
            messages=[{"role": "user", "content": "hello"}],
        )
        is None
    )


def test_projection_uses_the_anchor_request_prompt_and_tools() -> None:
    """usage 那次请求的 system/tools 与当前不同（例如刚切换联网），差异要进投影。"""
    tools = [{"name": "get_market_snapshot", "description": "行情快照"}]
    events = [
        _event(
            1,
            "turn/start",
            {
                "turn_id": "t1",
                "request": {
                    "prompt": {"text": "old system"},
                    "tools": {"schemas": []},
                },
            },
        ),
        _event(
            2,
            "assistant/message",
            {
                "turn_id": "t1",
                "usage": {"prompt_tokens": 100, "completion_tokens": 1, "total_tokens": 101},
            },
        ),
    ]
    usage = build_context_usage(
        events=events,
        params=_params(),
        system_prompt="new system prompt with web tools",
        tools=tools,
        messages=[],
    )

    expected = (
        100
        + estimate_text_tokens("new system prompt with web tools")
        - estimate_text_tokens("old system")
        + estimate_text_tokens(json.dumps(tools, ensure_ascii=False))
        - estimate_text_tokens(json.dumps([], ensure_ascii=False))
    )
    assert usage is not None
    assert usage.projected_tokens == expected
    assert usage.breakdown.tools_tokens == estimate_text_tokens(
        json.dumps(tools, ensure_ascii=False)
    )


def test_switching_models_hides_the_previous_models_usage() -> None:
    events = [
        _event(
            1,
            "turn/start",
            {
                "turn_id": "t1",
                "request": {
                    "model": "deepseek-flash",
                    "prompt": {"text": "sys"},
                    "tools": {"schemas": []},
                },
            },
        ),
        _event(
            2,
            "assistant/message",
            {"turn_id": "t1", "usage": {"prompt_tokens": 100}},
        ),
    ]

    usage = build_context_usage(
        events=events,
        params=_params(model="deepseek-v4-pro"),
        system_prompt="sys",
        tools=[],
        messages=[],
    )

    assert usage is None, "旧模型的 prompt 用量不能按新模型的窗口显示"


def test_cache_hit_average_spans_usage_events() -> None:
    events = [
        _event(
            1,
            "assistant/step",
            {
                "turn_id": "t1",
                "step": 1,
                "usage": {
                    "prompt_tokens": 100,
                    "prompt_cache_hit_tokens": 50,
                    "prompt_cache_miss_tokens": 50,
                },
            },
        ),
        _event(
            2,
            "assistant/message",
            {
                "turn_id": "t1",
                "usage": {
                    "prompt_tokens": 100,
                    "prompt_cache_hit_tokens": 90,
                    "prompt_cache_miss_tokens": 10,
                },
            },
        ),
    ]
    usage = build_context_usage(
        events=events,
        params=_params(),
        system_prompt="sys",
        tools=[],
        messages=[{"role": "assistant", "content": "done"}],
    )

    assert usage is not None
    assert usage.cache_hit_pct == 70.0
