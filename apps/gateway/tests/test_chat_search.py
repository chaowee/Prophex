"""DeepSeek Search/Fetch 客户端（§9，对齐 dsh 契约）。

钉：请求形状（need_content=false、ori_question 折叠截 128、count 钳位）、Fetch 输入
三道本地校验（scheme/凭据/本地内网）、重定向拒绝、错误分类。用 httpx MockTransport，
不发真实网络请求。
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from prophex_gateway.services.chat.search import (
    DeepSeekWebClient,
    WebSearchError,
    bound_ori_question,
    validate_fetch_url,
)


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> DeepSeekWebClient:
    return DeepSeekWebClient(transport=httpx.MockTransport(handler))


def _ok(body: dict[str, object]) -> httpx.Response:
    return httpx.Response(200, json=body)


# --- Fetch 输入校验 ---


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://example.com/a", True),
        ("http://example.com/a", True),
        ("ftp://example.com/a", False),
        ("https://user:pass@example.com/a", False),
        ("https://localhost/a", False),
        ("https://127.0.0.1/a", False),
        ("https://10.0.0.5/a", False),
        ("https://192.168.1.5/a", False),
        ("https://172.16.0.5/a", False),
        ("https://169.254.1.5/a", False),
        ("https://box.internal/a", False),
        ("https://box.local/a", False),
        ("https://box.localhost/a", False),
        # 会解析到回环的短写/十进制/十六进制。
        ("https://127.1/a", False),
        ("https://2130706433/a", False),
        ("https://0x7f000001/a", False),
        # CGNAT / Tailscale 保留段与 DNS 重绑定通配后缀。
        ("https://100.100.100.100/a", False),
        ("https://127.0.0.1.nip.io/a", False),
        ("https://10.0.0.1.sslip.io/a", False),
        ("https://" + "a" * 2_100 + ".com/a", False),
        ("https://8.8.8.8/a", True),
        ("   https://example.com/a   ", True),
        ("not-a-url", False),
    ],
)
def test_validate_fetch_url_blocks_credentials_and_private_hosts(url: str, ok: bool) -> None:
    if ok:
        assert validate_fetch_url(url).startswith("http")
    else:
        with pytest.raises(WebSearchError) as rejected:
            validate_fetch_url(url)
        assert rejected.value.code == "invalid_url"


def test_bound_ori_question_folds_whitespace_and_caps_at_128() -> None:
    assert bound_ori_question("  帮我\n\n看看   BTC ") == "帮我 看看 BTC"
    bounded = bound_ori_question("字" * 500)
    assert bounded is not None and len(bounded) == 128
    assert bound_ori_question("   ") is None
    assert bound_ori_question(None) is None


# --- Search ---


def test_search_sends_the_dsh_shaped_request_and_maps_results() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return _ok(
            {
                "results": [
                    {
                        "url": "https://a.example/1",
                        "title": "标题一",
                        "snippet": "摘要一",
                        "summary": "长" * 150_000,
                        "date": "2026-11-01",
                    },
                    {"url": "https://a.example/2", "title": "标题二", "snippet": "摘要二"},
                ]
            }
        )

    response = _client(handler).search(
        base_url="https://api.deepseek.com",
        api_key="sk-test",
        query="BTC 走势",
        count=None,
        ori_question="用户原来的问题",
    )

    assert captured["url"] == "https://api.deepseek.com/v1/tools/search"
    assert captured["auth"] == "Bearer sk-test"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["query"] == "BTC 走势"
    assert body["count"] == 10, "缺省 count = 10"
    assert body["need_content"] is False
    assert body["ori_question"] == "用户原来的问题"

    results = response["results"]
    assert isinstance(results, list) and len(results) == 2
    first = results[0]
    assert isinstance(first, dict)
    summary = first["summary"]
    assert isinstance(summary, str)
    # 客户端原样透传（超长 summary 的 10 万字符截断在工具层，见 test_chat_tools）。
    assert len(summary) == 150_000
    assert first["date"] == "2026-11-01"
    second = results[1]
    assert isinstance(second, dict)
    assert "summary" not in second, "客户端原样透传；缺 summary 键由工具层整形补齐"


def test_search_clamps_count_and_omits_blank_ori_question() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return _ok({"results": []})

    _client(handler).search(
        base_url="https://api.deepseek.com",
        api_key="sk-test",
        query="q",
        count=99,
        ori_question="   ",
    )
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["count"] == 10
    assert "ori_question" not in body


# --- Fetch ---


def test_fetch_returns_markdown_content() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.deepseek.com/v1/tools/fetch"
        return _ok({"content": "# 页面正文"})

    response = _client(handler).fetch(
        base_url="https://api.deepseek.com", api_key="sk-test", url="https://example.com/a"
    )
    assert response["content"] == "# 页面正文"


def test_fetch_rejects_redirects_instead_of_following() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://evil.example/"})

    with pytest.raises(WebSearchError) as rejected:
        _client(handler).fetch(
            base_url="https://api.deepseek.com", api_key="sk-test", url="https://example.com/a"
        )
    assert rejected.value.code == "redirect_rejected"


def test_fetch_error_statuses_are_classified() -> None:
    def handler_401(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="bad key")

    with pytest.raises(WebSearchError) as unauthorized:
        _client(handler_401).fetch(
            base_url="https://api.deepseek.com", api_key="sk", url="https://example.com"
        )
    assert unauthorized.value.code == "http_401", "与分析侧 ProviderRegistryError 的码同族"

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow")

    with pytest.raises(WebSearchError) as timed_out:
        _client(handler_timeout).fetch(
            base_url="https://api.deepseek.com", api_key="sk", url="https://example.com"
        )
    assert timed_out.value.code == "request_timeout"


def test_proxy_errors_are_stable_and_redacted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ProxyError("proxy=http://user:secret@127.0.0.1:7890 refused")

    client = _client(handler)
    with pytest.raises(WebSearchError) as failure:
        client.fetch(base_url="https://api.deepseek.com", api_key="sk", url="https://example.com")
    client.close()

    assert failure.value.code == "proxy_error"
    assert "secret" not in str(failure.value)
