"""Chat 流式 provider 客户端（§6.2 / 取消语义）。

用 httpx `MockTransport` 喂 SSE 帧，钉：增量合并（正文/思考/按 index 合并的
tool_calls）、usage 记账、错误分类（含上下文超限单列）、**块边界取消**、坏帧如实报。
不发真实网络请求。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence

import httpx
import pytest

from prophex_gateway.services.chat.provider import (
    ChatProviderError,
    ChatStreamCancelled,
    ChatStreamResult,
    DeepSeekChatClient,
)


def _client(handler: httpx.Response | Iterator[httpx.Response]) -> DeepSeekChatClient:
    def _handle(request: httpx.Request) -> httpx.Response:
        if isinstance(handler, httpx.Response):
            return handler
        return next(handler)

    return DeepSeekChatClient(transport=httpx.MockTransport(_handle))


def _sse_response(frames: Sequence[object]) -> httpx.Response:
    lines: list[bytes] = []
    for frame in frames:
        encoded = "[DONE]" if frame == "[DONE]" else json.dumps(frame)
        lines.append(f"data: {encoded}\n\n".encode("utf-8"))
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=iter(lines))


def _run(
    client: DeepSeekChatClient,
    *,
    should_stop: Callable[[], bool] = lambda: False,
    on_text: Callable[[str], None] | None = None,
    on_thinking: Callable[[str], None] | None = None,
) -> ChatStreamResult:
    return client.stream_chat(
        base_url="https://mock",
        api_key="sk-test",
        model="deepseek-flash",
        messages=[{"role": "user", "content": "hi"}],
        tools=None,
        max_tokens=100,
        thinking_enabled=False,
        reasoning_effort=None,
        stream_idle_timeout_seconds=5.0,
        should_stop=should_stop,
        on_thinking_delta=on_thinking or (lambda text: None),
        on_text_delta=on_text or (lambda text: None),
    )


def test_text_and_usage_are_merged_from_deltas() -> None:
    frames = [
        {"choices": [{"delta": {"content": "你好"}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": "，世界"}, "finish_reason": None}]},
        {
            "choices": [{"delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
        "[DONE]",
    ]
    seen: list[str] = []
    result = _run(_client(_sse_response(frames)), on_text=seen.append)

    assert result.text == "你好，世界"
    assert result.thinking == ""
    assert result.tool_calls == []
    assert result.finish_reason == "stop"
    assert result.usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    assert seen == ["你好", "，世界"]


def test_prompt_tokens_details_cached_tokens_maps_on_chat_usage() -> None:
    frames = [
        {
            "choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 5000,
                "completion_tokens": 300,
                "prompt_tokens_details": {"cached_tokens": 4200},
            },
        },
        "[DONE]",
    ]
    result = _run(_client(_sse_response(frames)))
    assert result.usage == {
        "prompt_tokens": 5000,
        "completion_tokens": 300,
        "prompt_cache_hit_tokens": 4200,
    }


def test_reasoning_deltas_become_thinking_with_field_aliases() -> None:
    frames = [
        {"choices": [{"delta": {"reasoning_content": "先想"}}]},
        {"choices": [{"delta": {"reasoning": "一步"}}]},
        {"choices": [{"delta": {"content": "答"}, "finish_reason": None}]},
        "[DONE]",
    ]
    seen: list[str] = []
    result = _run(_client(_sse_response(frames)), on_thinking=seen.append)
    assert result.thinking == "先想一步"
    assert result.text == "答"
    assert seen == ["先想", "一步"]


def test_tool_call_deltas_merge_by_index_across_chunks() -> None:
    frames = [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "id": "c1", "function": {"name": "get_kline_range"}}
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": '{"sym'}},
                            {
                                "index": 1,
                                "id": "c2",
                                "function": {"name": "tool_b", "arguments": "{}"},
                            },
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [{"index": 0, "function": {"arguments": 'bol":"BTCUSDT"}'}}]
                    }
                }
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        "[DONE]",
    ]
    result = _run(_client(_sse_response(frames)))

    assert result.finish_reason == "tool_calls"
    assert [(call.call_id, call.name, call.arguments) for call in result.tool_calls] == [
        ("c1", "get_kline_range", '{"symbol":"BTCUSDT"}'),
        ("c2", "tool_b", "{}"),
    ]


def test_stop_flag_between_chunks_aborts_the_stream() -> None:
    frames = [
        {"choices": [{"delta": {"content": "第一段"}}]},
        {"choices": [{"delta": {"content": "第二段"}}]},
    ]

    def should_stop() -> bool:
        return len(seen) >= 1  # 第一段到达后即停

    seen: list[str] = []
    with pytest.raises(ChatStreamCancelled):
        _run(
            _client(_sse_response(frames)),
            should_stop=should_stop,
            on_text=seen.append,
        )
    assert seen == ["第一段"], "取消发生在块边界：已流出的块保留，之后的不再读"


def test_error_statuses_are_classified() -> None:
    with pytest.raises(ChatProviderError) as rate_limited:
        _run(_client(httpx.Response(429, text="rate limited")))
    assert rate_limited.value.code == "http_429_rate_limited"

    with pytest.raises(ChatProviderError) as context_window:
        _run(_client(httpx.Response(400, text='{"error": "maximum context length exceeded"}')))
    assert context_window.value.code == "context_window_exceeded"

    with pytest.raises(ChatProviderError) as unauthorized:
        _run(_client(httpx.Response(401, text="bad key")))
    assert unauthorized.value.code == "http_401_unauthorized"


def test_missing_api_key_fails_before_any_request() -> None:
    client = _client(_sse_response(["[DONE]"]))
    with pytest.raises(ChatProviderError) as missing:
        client.stream_chat(
            base_url="https://mock",
            api_key=None,
            model="deepseek-flash",
            messages=[],
            tools=None,
            max_tokens=1,
            thinking_enabled=False,
            reasoning_effort=None,
            stream_idle_timeout_seconds=5.0,
            should_stop=lambda: False,
            on_thinking_delta=lambda text: None,
            on_text_delta=lambda text: None,
        )
    assert missing.value.code == "api_key_missing"


def test_malformed_sse_frames_fail_honestly() -> None:
    # 原始字节直接当帧：_sse_response 会把字符串二次 JSON 编码，测不到坏帧本身。
    raw = httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=iter([b"data: {not-json\n\n"])
    )
    with pytest.raises(ChatProviderError) as bad_json:
        _run(_client(raw))
    assert bad_json.value.code == "invalid_response_json"

    incomplete = [
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "tool_a"}}]}}]},
        "[DONE]",
    ]
    with pytest.raises(ChatProviderError) as incomplete_call:
        _run(_client(_sse_response(incomplete)))
    assert incomplete_call.value.code == "invalid_response_shape"


def test_request_payload_carries_streaming_and_tool_fields() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        captured["auth"] = request.headers.get("Authorization")
        return _sse_response(
            [
                {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]},
                "[DONE]",
            ]
        )

    client = DeepSeekChatClient(transport=httpx.MockTransport(handler))
    _run(client)

    body = captured["body"]
    assert isinstance(body, dict)
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["thinking"] == {"type": "disabled"}
    assert body["max_tokens"] == 100
    assert "temperature" not in body and "top_p" not in body
    assert captured["auth"] == "Bearer sk-test"


def test_stream_without_finish_reason_or_done_is_closed() -> None:
    with pytest.raises(ChatProviderError) as closed:
        _run(_client(_sse_response([])))
    assert closed.value.code == "stream_closed"


def test_empty_completed_stream_is_an_error() -> None:
    frames = [
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        "[DONE]",
    ]
    with pytest.raises(ChatProviderError) as empty:
        _run(_client(_sse_response(frames)))
    assert empty.value.code == "empty_response"


def test_length_truncated_tool_call_is_not_returned() -> None:
    frames = [
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "c1",
                                "function": {
                                    "name": "get_kline_range",
                                    "arguments": '{"symbol": "BTC"',
                                },
                            }
                        ]
                    },
                    "finish_reason": None,
                }
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "length"}]},
        "[DONE]",
    ]
    result = _run(_client(_sse_response(frames)))
    assert result.finish_reason == "length"
    assert result.tool_calls == [], "截断的 tool_call 参数不能执行"


def test_non_sse_json_completion_body_shares_the_parser() -> None:
    body = {
        "choices": [
            {
                "message": {
                    "content": "答",
                    "reasoning_content": "想",
                    "tool_calls": [{"id": "c1", "function": {"name": "tool_a", "arguments": "{}"}}],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 3,
            "prompt_tokens_details": {"cached_tokens": 8},
        },
    }
    response = httpx.Response(200, headers={"content-type": "application/json"}, json=body)
    result = _run(_client(response))

    assert result.text == "答"
    assert result.thinking == "想"
    assert result.finish_reason == "tool_calls"
    assert [(call.call_id, call.name, call.arguments) for call in result.tool_calls] == [
        ("c1", "tool_a", "{}")
    ]
    assert result.usage == {
        "prompt_tokens": 12,
        "completion_tokens": 3,
        "prompt_cache_hit_tokens": 8,
    }


def test_stream_request_timeout_shape_is_shared() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["timeout"] = request.extensions.get("timeout")
        return _sse_response(
            [{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}, "[DONE]"]
        )

    _run(DeepSeekChatClient(transport=httpx.MockTransport(handler)))
    timeout = captured["timeout"]
    assert isinstance(timeout, dict)
    assert timeout == {"connect": 10.0, "read": 5.0, "write": 30.0, "pool": 30.0}


def test_quota_forbidden_and_server_errors_are_classified() -> None:
    for status, code in (
        (402, "http_402_quota"),
        (403, "http_403_forbidden"),
        (503, "http_5xx_server"),
    ):
        with pytest.raises(ChatProviderError) as failure:
            _run(_client(httpx.Response(status, text="upstream")))
        assert failure.value.code == code


def test_proxy_error_fails_fast_without_leaking_proxy_credentials() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ProxyError("proxy=http://user:secret@127.0.0.1:7890 refused")

    client = DeepSeekChatClient(transport=httpx.MockTransport(handler))
    with pytest.raises(ChatProviderError) as failure:
        _run(client)

    assert failure.value.code == "proxy_error"
    assert "secret" not in str(failure.value)
    assert calls == 1, "代理错误不该被当成连接阶段故障重试"
    client.close()
