"""Chat 联网工具（§7.4 /）。

从 `test_chat_tools.py` 拆出：搜索/抓取的 schema 开关、预算、限速、截断与 URL 校验
单独成簇，既守住行数预算，也让联网边界一眼可读。核心只读工具仍由 `test_chat_tools.py`
覆盖。
"""

from __future__ import annotations

import json
import time

import pytest
from test_chat_tools import FakeWebClient, _call, _payload, _registry

from prophex_gateway.models.chat import ChatToolCallPlan
from prophex_gateway.services.chat.contracts import ToolRunBudget


def test_web_tools_only_enter_schema_when_enabled() -> None:
    registry = _registry()

    def schema_names(schemas: list[dict[str, object]]) -> set[str]:
        names: set[str] = set()
        for schema in schemas:
            function = schema["function"]
            assert isinstance(function, dict)
            names.add(str(function["name"]))
        return names

    closed_names = schema_names(registry.tool_schemas(web_enabled=False))
    open_names = schema_names(registry.tool_schemas(web_enabled=True))
    assert "web_search" not in closed_names and "web_fetch" not in closed_names
    assert {"web_search", "web_fetch"} <= open_names
    assert "get_kline_range" in closed_names


def test_web_tools_refuse_to_run_when_disabled() -> None:
    registry = _registry()
    outcome = _call(registry, "web_search", {"query": "btc"}, web_enabled=False)
    assert outcome.is_error is True
    assert _payload(outcome)["code"] == "web_disabled"


def test_web_search_sends_user_question_as_ori_question_and_truncates_summary() -> None:
    web = FakeWebClient()
    web.search_response = {"results": [{"url": "u", "title": "t", "summary": "长" * 150_000}]}
    registry = _registry(web=web)
    outcome = _call(registry, "web_search", {"query": "BTC 新闻"}, web_enabled=True)
    assert outcome.is_error is False
    sent = web.search_calls[0]
    assert sent["ori_question"] == "用户原问题", "ori_question 取的是用户本轮原话"
    assert sent["base_url"] == "https://api.deepseek.com"
    payload = _payload(outcome)
    summary = payload["results"][0]["summary"]
    assert isinstance(summary, str) and len(summary) == 2_001, "每源摘要按 2k 截断"
    assert summary.endswith("…")
    assert payload["truncated"] is True, "截断必须是可读信号，不是静默"


def test_web_fetch_budget_exhausts_after_three_pages() -> None:
    web = FakeWebClient()
    registry = _registry(web=web)
    budget = ToolRunBudget(turn_question="")
    for _ in range(3):
        outcome = registry.execute_batch(
            [
                ChatToolCallPlan(
                    call_id="c",
                    name="web_fetch",
                    arguments=json.dumps({"url": "https://example.com"}),
                )
            ],
            web_enabled=True,
            budget=budget,
            should_stop=lambda: False,
        )
        assert outcome[0].is_error is False
    fourth = registry.execute_batch(
        [
            ChatToolCallPlan(
                call_id="c", name="web_fetch", arguments=json.dumps({"url": "https://example.com"})
            )
        ],
        web_enabled=True,
        budget=budget,
        should_stop=lambda: False,
    )
    assert fourth[0].is_error is True
    assert json.loads(fourth[0].content)["code"] == "fetch_budget_exhausted"
    assert len(web.fetch_calls) == 3, "配额用完后不再发出请求"


def test_web_fetch_failure_releases_the_budget_page() -> None:
    web = FakeWebClient()
    web.fetch_response = {"content": None}
    registry = _registry(web=web)
    budget = ToolRunBudget(turn_question="")
    for _ in range(3):
        outcome = registry.execute_batch(
            [
                ChatToolCallPlan(
                    call_id="c",
                    name="web_fetch",
                    arguments=json.dumps({"url": "https://example.com"}),
                )
            ],
            web_enabled=True,
            budget=budget,
            should_stop=lambda: False,
        )
        assert outcome[0].is_error is True
        assert json.loads(outcome[0].content)["code"] == "invalid_response_shape"

    web.fetch_response = {"content": "正文"}
    success = registry.execute_batch(
        [
            ChatToolCallPlan(
                call_id="c", name="web_fetch", arguments=json.dumps({"url": "https://example.com"})
            )
        ],
        web_enabled=True,
        budget=budget,
        should_stop=lambda: False,
    )
    assert success[0].is_error is False, "失败不占配额：三次失败后仍能成功读一页"


def test_web_search_caps_the_total_transcript_and_marks_truncation() -> None:
    web = FakeWebClient()
    web.search_response = {
        "results": [
            {"url": f"https://e/{index}", "title": "t", "summary": "长" * 5_000}
            for index in range(10)
        ]
    }
    registry = _registry(web=web)
    payload = _payload(_call(registry, "web_search", {"query": "BTC"}, web_enabled=True))

    assert payload["truncated"] is True
    assert len(payload["results"]) < 10, "总预算装不下 10×5000 字"
    total = sum(len(str(item.get("summary") or "")) for item in payload["results"])
    assert total <= 20_000, "搜索结果的总字符数有硬上限"


def test_web_search_is_throttled_to_five_qps(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [1_000.0]
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", fake_sleep)
    web = FakeWebClient()
    registry = _registry(web=web)

    _call(registry, "web_search", {"query": "a"}, web_enabled=True)
    _call(registry, "web_search", {"query": "b"}, web_enabled=True)

    assert sleeps == [0.2], "第二次 search 起点至少间隔 200ms（5 QPS）"


def test_web_fetch_rejects_private_url_before_any_request() -> None:
    web = FakeWebClient()
    registry = _registry(web=web)
    outcome = _call(registry, "web_fetch", {"url": "https://192.168.1.1/admin"}, web_enabled=True)
    assert outcome.is_error is True
    assert _payload(outcome)["code"] == "invalid_url"
    assert web.fetch_calls == [], "本地校验挡在请求之前"


def test_web_not_configured_is_an_error_outcome() -> None:
    registry = _registry(web=FakeWebClient())
    registry._web_credential_resolver = lambda: None  # noqa: SLF001 - 测试注入无凭据
    outcome = _call(registry, "web_search", {"query": "q"}, web_enabled=True)
    assert outcome.is_error is True
    assert _payload(outcome)["code"] == "web_not_configured"
