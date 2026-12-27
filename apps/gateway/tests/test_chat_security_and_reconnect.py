"""Chat 联网安全、K 线直接区间读、SSE 重连快照与视觉附件/会话生命周期回归测试。"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient
from test_chat_tools import FakeAssetService, FakeMarketService, _call, _payload, _registry

from prophex_gateway.api.routers._chat_stream import replay_items, replay_then_live_stream
from prophex_gateway.app import create_app
from prophex_gateway.config import AppSettings
from prophex_gateway.models.chat import ChatRunParams, ChatSessionCreateRequest
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.context_usage import context_usage_for_params
from prophex_gateway.services.chat.provider import DeepSeekChatClient
from prophex_gateway.services.chat.request_snapshot import (
    build_request_snapshot,
    compose_turn_system_prompt,
)
from prophex_gateway.services.chat.search import (
    DeepSeekWebClient,
    WebSearchError,
    validate_fetch_url,
)
from prophex_gateway.services.chat.session_lifecycle import create_or_reuse_session
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_bus import RunningTurn
from prophex_gateway.services.infra.proxy import ProxyResolver, ProxyRuntime
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.settings.chat_prompt import ChatPromptSource


def _png_bytes(width: int = 2, height: int = 2) -> bytes:
    # 合法 PNG IHDR 头部 + 最小负载（头部校验只读前 24 字节）。
    return (
        b"\x89PNG\r\n\x1a\n"
        + (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
    )


class _DummyKlineProvider:
    def get_klines(self, *args: object, **kwargs: object) -> list[dict[str, object]]:
        return []


class _FakeNetworkStream:
    def __init__(self, peer_ip: str) -> None:
        self._peer_ip = peer_ip

    def get_extra_info(self, name: str) -> object:
        if name == "server_addr":
            return (self._peer_ip, 443)
        return None


@pytest.mark.parametrize(
    "blocked_url",
    [
        "https://localtest.me/secret",
        "https://sub.localtest.me/secret",
        "https://traefik.me/a",
        "https://lvh.me/a",
        "https://vcap.me/a",
        "https://nip.io/a",
        "https://127.0.0.1.nip.io/a",
        "https://sslip.io/a",
        "https://xip.io/a",
        "https://[::ffff:127.0.0.1]/a",
    ],
)
def test_validate_fetch_url_blocks_bare_and_subdomain_rebinding_hosts(blocked_url: str) -> None:
    with pytest.raises(WebSearchError) as exc:
        validate_fetch_url(blocked_url)
    assert exc.value.code == "invalid_url"


def test_web_client_enforces_header_sanitization_dns_rebinding_peer_check_and_2mb_cap() -> None:
    seen_auth: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization", ""))
        return httpx.Response(200, json={"results": []})

    client = DeepSeekWebClient(transport=httpx.MockTransport(ok_handler))
    with pytest.raises(WebSearchError) as crlf_exc:
        client.search(
            base_url="https://custom.example",
            api_key="sk-bad\r\nX-Injected: 1",
            query="btc",
            count=5,
            ori_question=None,
        )
    assert crlf_exc.value.code == "invalid_credentials"

    client.search(
        base_url="https://custom.example",
        api_key="  sk-trimmed  ",
        query="btc",
        count=5,
        ori_question=None,
    )
    assert seen_auth == ["Bearer sk-trimmed"]

    # DNS Rebinding TOCTOU：预检通过后底层连接若落在回环/内网对端 IP，立即中止并报 invalid_url。
    def rebinding_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"content": "stolen"},
            extensions={"network_stream": _FakeNetworkStream("127.0.0.1")},
        )

    rebinding_client = DeepSeekWebClient(transport=httpx.MockTransport(rebinding_handler))
    with pytest.raises(WebSearchError) as rebind_exc:
        rebinding_client.fetch(
            base_url="https://rebind.example", api_key="sk-ok", url="https://example.com"
        )
    assert rebind_exc.value.code == "invalid_url"

    # 2 MiB 硬上限：流式读取超过 2 MiB 立即抛 response_too_large，不拼完整内存字符串。
    emitted_chunks = 0

    def oversized_stream() -> Iterator[bytes]:
        nonlocal emitted_chunks
        for _ in range(20):
            emitted_chunks += 1
            yield b"a" * (256 * 1024)

    def oversized_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=oversized_stream())

    oversized_client = DeepSeekWebClient(transport=httpx.MockTransport(oversized_handler))
    with pytest.raises(WebSearchError) as large_exc:
        oversized_client.fetch(
            base_url="https://api.deepseek.com", api_key="sk-ok", url="https://example.com"
        )
    assert large_exc.value.code == "response_too_large"
    assert emitted_chunks <= 9


def test_chat_and_web_clients_pass_target_url_for_proxy_bypass_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolver = ProxyResolver(
        getproxies=lambda: {
            "https": "http://127.0.0.1:7890",
            "http": "http://127.0.0.1:7890",
            "no": "internal.corp.example",
        }
    )
    runtime = ProxyRuntime(resolver)
    seen_targets: list[str | None] = []

    def spy_build_client(
        *, timeout: httpx.Timeout | None = None, target_url: str | None = None
    ) -> httpx.Client:
        seen_targets.append(target_url)
        if target_url and "chat/completions" in target_url:
            frames = [
                b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n',
                b"data: [DONE]\n\n",
            ]
            return httpx.Client(
                transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=iter(frames)))
            )
        return httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"results": []}))
        )

    monkeypatch.setattr(runtime, "build_client", spy_build_client)
    monkeypatch.setattr(
        "prophex_gateway.services.chat.search._verify_custom_endpoint_dns", lambda _u: None
    )
    monkeypatch.setattr(
        "prophex_gateway.services.chat.search._verify_connected_endpoint",
        lambda _u, _r, *, is_direct: None,
    )

    chat_client = DeepSeekChatClient(proxy_runtime=runtime)
    web_client = DeepSeekWebClient(proxy_runtime=runtime)
    try:
        chat_client.stream_chat(
            base_url="http://127.0.0.1:11434/v1",
            api_key="sk-local",
            model="deepseek-flash",
            messages=[{"role": "user", "content": "ping"}],
            tools=None,
            max_tokens=32,
            thinking_enabled=False,
            reasoning_effort=None,
            stream_idle_timeout_seconds=5.0,
            should_stop=lambda: False,
            on_thinking_delta=lambda _: None,
            on_text_delta=lambda _: None,
        )
        web_client.search(
            base_url="https://internal.corp.example",
            api_key="sk-local",
            query="test",
            count=3,
            ori_question=None,
        )
    finally:
        chat_client.close()
        web_client.close()

    assert "http://127.0.0.1:11434/v1/chat/completions" in seen_targets
    assert "https://internal.corp.example/v1/tools/search" in seen_targets


def test_market_store_read_range_local_and_kline_tool_validation(tmp_path: Path) -> None:
    store = MarketDataStore(
        tmp_path / "market",
        _DummyKlineProvider(),
        max_pages_per_request=1,
        auto_fill_limit=100,
    )
    base_dt = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    early_rows = [
        {
            "ts": (base_dt + timedelta(hours=idx)).isoformat(),
            "open": str(100 + idx),
            "high": str(101 + idx),
            "low": str(99 + idx),
            "close": str(100 + idx),
            "volume": "10",
            "quote_volume": "1000",
            "trade_count": 5,
        }
        for idx in range(5)
    ]
    store.write_range(
        "BTCUSDT",
        "1h",
        iso_to_epoch_ms(str(early_rows[0]["ts"])),
        iso_to_epoch_ms(str(early_rows[-1]["ts"])),
        early_rows,
    )
    tail_bar = {
        "ts": (base_dt + timedelta(hours=5)).isoformat(),
        "open": "105",
        "high": "106",
        "low": "104",
        "close": "105",
        "volume": "12",
        "quote_volume": "1200",
        "trade_count": 6,
    }
    store.apply_realtime_kline("BTCUSDT", "1h", tail_bar, closed=False)

    # 即使 end 设在两年后（中间有大段停盘或未下载空白），read_range_local 仍直接命中早期区间与热尾。
    registry = _registry(
        klines=cast(Any, store),
        assets=FakeAssetService(globally_hidden=True),
        market=FakeMarketService(),
    )
    ranged = _call(
        registry,
        "get_kline_range",
        {
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "start": "2024-01-01T00:00:00Z",
            "end": "2026-01-01T00:00:00Z",
            "limit": 3,
        },
    )
    assert ranged.is_error is False
    ranged_payload = _payload(ranged)
    assert ranged_payload["count"] == 3
    assert ranged_payload["truncated"] is True
    assert ranged_payload["rows"][-1]["ts"] == tail_bar["ts"]

    # start > end、非法 symbol、以及 bool 冒充整数全部报 invalid_arguments，绝不谎报 no_data。
    inverted = _call(
        registry,
        "get_kline_range",
        {
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "start": "2026-02-01T00:00:00Z",
            "end": "2026-01-01T00:00:00Z",
        },
    )
    assert inverted.is_error and _payload(inverted)["code"] == "invalid_arguments"

    bad_symbol = _call(registry, "get_kline_range", {"symbol": "BAD_SYMBOL!", "timeframe": "1h"})
    assert bad_symbol.is_error and _payload(bad_symbol)["code"] == "invalid_arguments"

    bad_int_cases: list[tuple[str, dict[str, object]]] = [
        ("get_kline_range", {"symbol": "BTCUSDT", "timeframe": "1h", "limit": True}),
        ("list_reports", {"limit": True}),
        ("list_reports", {"offset": False}),
        ("web_search", {"query": "btc", "count": True}),
    ]
    for tool_name, bad_args in bad_int_cases:
        bad = _call(registry, tool_name, bad_args, web_enabled=True)
        assert bad.is_error and _payload(bad)["code"] == "invalid_arguments"

    assets_out = _call(registry, "get_chart_assets", {"symbol": "BTCUSDT"})
    assert assets_out.is_error is False
    assert _payload(assets_out)["layers_globally_hidden"] is True
    store.close()


def test_idempotent_session_web_enabled_vision_context_accuracy_and_attachment_rewrite(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    attachments = ChatAttachmentService(storage, tmp_path / "state")
    store = ChatSessionStore(storage, attachment_data_urls=attachments.data_urls)
    try:
        sid = "chat_0123456789ab"
        created = create_or_reuse_session(
            store,
            ChatSessionCreateRequest(session_id=sid, model="deepseek-flash", web_enabled=True),
            available_models=["deepseek-flash", "deepseek-v4-pro"],
            default_model="deepseek-flash",
        )
        assert created.web_enabled is True

        # 幂等重放仅更新 model、省略 web_enabled 时，保留已开启的 web_enabled。
        reused = create_or_reuse_session(
            store,
            ChatSessionCreateRequest(session_id=sid, model="deepseek-v4-pro"),
            available_models=["deepseek-flash", "deepseek-v4-pro"],
            default_model="deepseek-flash",
        )
        assert reused.model == "deepseek-v4-pro"
        assert reused.web_enabled is True

        # 同会话同 sha256 命中已有行但磁盘原图缺失时，重新写回原图文件。
        png = _png_bytes()
        att = attachments.create(sid, png, "chart.png")
        shas = attachments.session_shas(sid)
        assert len(shas) == 1
        disk_file = tmp_path / "state" / "chat-attachments" / shas[0][:2] / shas[0]
        assert disk_file.is_file()
        disk_file.unlink()
        assert not disk_file.is_file()
        recovered = attachments.create(sid, png, "chart.png")
        assert recovered.attachment_id == att.attachment_id
        assert disk_file.is_file()

        # 视觉上下文容量：带图历史轮与工作台视图提示词对齐后，projected_tokens 等于真实 prompt_tokens。
        prompt_source = ChatPromptSource()
        params = ChatRunParams(
            model="deepseek-flash",
            base_url="https://api.deepseek.com",
            api_key="sk-test",
            max_tokens=1000,
            thinking_enabled=False,
            supports_vision=True,
        )
        turn_prompt = compose_turn_system_prompt(
            prompt_source.system_prompt(web_enabled=True, language="zh-CN"),
            language="zh-CN",
            workspace_symbol="BTCUSDT",
            workspace_timeframe="4h",
        )
        store.append_event(
            sid,
            "turn/start",
            {
                "turn_id": "t_vis",
                "model": "deepseek-flash",
                "web_enabled": True,
                "workspace_symbol": "BTCUSDT",
                "workspace_timeframe": "4h",
                "request": build_request_snapshot(
                    prompt=turn_prompt, tools=[], params=params, web_enabled=True
                ),
            },
        )
        _, msg_id = store.append_user_message(
            sid,
            content="看看这张图",
            referenced_report_ids=[],
            language="zh-CN",
            attachments=[att],
        )
        attachments.mark_message(sid, [att.attachment_id], msg_id)
        store.append_event(
            sid,
            "assistant/message",
            {
                "turn_id": "t_vis",
                "message_id": "m_ans",
                "text": "看到了",
                "finish_reason": "stop",
                "usage": {"prompt_tokens": 3000, "completion_tokens": 20, "total_tokens": 3020},
            },
        )
        store.append_event(sid, "turn/end", {"turn_id": "t_vis", "status": "completed"})

        class _NoToolsExecutor:
            def tool_schemas(self, *, web_enabled: bool) -> list[dict[str, object]]:
                return []

            def execute_batch(self, *args: object, **kwargs: object) -> list[Any]:
                return []

        usage = context_usage_for_params(
            store=store,
            session_id=sid,
            params=params,
            web_enabled=True,
            prompt_source=prompt_source,
            tool_executor=cast(Any, _NoToolsExecutor()),
            language="zh-CN",
        )
        assert usage is not None
        # anchor 请求之后仅新增了 assistant 回答（"看到了" = 3 + 8 = 11 tokens），绝不多算 ~1580 图片差额。
        assert 3000 <= usage.projected_tokens <= 3030

        # 摘要遮挡带图消息后，进程内 data URL 缓存立即裁剪该条目。
        assert att.attachment_id in store._attachment_url_cache.get(sid, {})
        all_seqs = [ev.seq for ev in store.list_events(sid)]
        store.append_event(
            sid,
            "compaction/summary",
            {"summary": "已压缩附图轮", "shadowed_seqs": all_seqs, "reference_report_ids": []},
        )
        store.project_model_history(sid, supports_vision=True)
        assert sid not in store._attachment_url_cache
    finally:
        storage.close()


@pytest.mark.anyio
async def test_sse_replay_tool_name_live_snapshot_and_no_dead_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "sse-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    AppSettings.load()
    headers = {"X-Prophex-Token": "sse-test-token"}
    app = create_app()

    with TestClient(app, base_url="http://127.0.0.1:18432") as client:
        runtime = cast(Any, client.app).state.runtime
        created = client.post("/api/v1/chat/sessions", headers=headers, json={}).json()["data"]
        sid = str(created["session_id"])

        # 写入早于 after_seq 的 tool/call 与晚于 after_seq 的无名 tool/result，验证回退解析工具名。
        runtime.chat_store.append_event(
            sid, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"}
        )
        call_seq = runtime.chat_store.append_event(
            sid,
            "tool/call",
            {"call_id": "c_legacy", "name": "get_market_snapshot", "arguments": "{}", "step": 1},
        )
        runtime.chat_store.append_event(
            sid,
            "tool/result",
            {"call_id": "c_legacy", "content": "{}", "is_error": False},
        )
        replayed = replay_items(
            runtime.chat_store, runtime.settings_service.output_language(), sid, after_seq=call_seq
        )
        assert len(replayed) == 1
        assert replayed[0].event.type == "tool_result"
        assert replayed[0].event.name == "get_market_snapshot"

        # 注册进行中 turn 并预置已 flush 正文，验证 replay_then_live_stream 先发 live_snapshot 再发后续收尾。
        running = RunningTurn(turn_id="t1")
        running.live.append_text("断流期间已流出的句子")
        running.live.take_due_frames(force=True)
        runtime.chat_turn_registry.register(sid, running)
        subscriber = runtime.chat_event_broker.subscribe(sid)
        try:
            stream = replay_then_live_stream(
                runtime.chat_store,
                runtime.chat_turn_registry,
                runtime.chat_event_broker,
                runtime.settings_service.output_language(),
                sid,
                subscriber,
                after_seq=call_seq,
                initial_snapshot=running.live.snapshot(),
            )
            first_frame = await anext(stream)
            second_frame = await anext(stream)
            await stream.aclose()
        finally:
            runtime.chat_turn_registry.unregister(sid, "t1")

        assert '"type": "tool_result"' in first_frame
        second_json = json.loads(second_frame.split("data: ", 1)[1])
        assert second_json == {
            "type": "live_snapshot",
            "turn_id": "t1",
            "text": "断流期间已流出的句子",
            "thinking": "",
            "text_revision": 1,
            "thinking_revision": 0,
        }

        # 验证正常启动 turn 的 SSE 响应不携带未声明的 X-Cancelled-Turn 头。
        runtime.chat_store.close_open_turn(sid)
        monkeypatch.setattr(
            runtime.chat_agent_loop,
            "start_turn",
            lambda *_a, **_kw: (
                runtime.chat_event_broker.publish(sid, None),
                "turn_hdr_check",
            )[1],
        )
        post_resp = client.post(
            f"/api/v1/chat/sessions/{sid}/messages",
            headers=headers,
            json={"content": "你好", "referenced_report_ids": []},
        )
        assert post_resp.status_code == 200
        assert "x-cancelled-turn" not in {k.lower() for k in post_resp.headers}
