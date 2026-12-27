"""ContextVar 语言上下文：请求中间件、依赖读取与后台任务继承。"""

from __future__ import annotations

import asyncio
from threading import Event, Lock
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.deps import get_output_language
from prophex_gateway.app import RequestLanguageMiddleware
from prophex_gateway.localization import (
    bind_output_language,
    bound_output_language,
    current_output_language,
    format_role_label,
    localize,
    output_language_context,
    reset_output_language,
    resolve_error_message,
)
from prophex_gateway.models.prompting import PromptBuildResult
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.analysis.persona_runner_service import (
    PersonaExecutionPayload,
    PersonaRunnerService,
)
from prophex_gateway.services.research.research_service import ResearchService
from prophex_gateway.services.research.sync_job_service import SyncJobService
from prophex_gateway.services.task.task_executor import TaskExecutor
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator


def test_output_language_context_binds_resets_and_respects_explicit_language() -> None:
    assert current_output_language() == "zh-CN"
    assert bound_output_language() is None
    assert localize("direction.long") == "偏多"
    assert format_role_label("Technical") == "技术面分析"
    assert resolve_error_message("invalid_symbol") == "交易对格式无效"

    token = bind_output_language("en-US")
    try:
        assert current_output_language() == "en-US"
        assert bound_output_language() == "en-US"
        assert localize("direction.long") == "Long"
        assert format_role_label("Technical") == "Technical"
        assert resolve_error_message("invalid_symbol") == "Invalid symbol format."
        assert localize("direction.long", "zh-CN") == "偏多"
        assert resolve_error_message("invalid_symbol", "zh-CN") == "交易对格式无效"
        with output_language_context("zh-CN"):
            assert current_output_language() == "zh-CN"
            with output_language_context("en-US"):
                assert localize("role.technical") == "Technical"
            assert current_output_language() == "zh-CN"
        assert current_output_language() == "en-US"
    finally:
        reset_output_language(token)
    assert current_output_language() == "zh-CN"
    assert bound_output_language() is None


def test_request_language_middleware_binds_saved_language_per_request_and_resets() -> None:
    state = {"language": "en-US"}
    runtime = SimpleNamespace(
        settings_service=SimpleNamespace(output_language=lambda: state["language"])
    )
    observed: list[tuple[str, str | None]] = []

    async def call(path: str) -> None:
        async def downstream(_scope: object, _receive: object, _send: object) -> None:
            observed.append((current_output_language(), bound_output_language()))
            if path == "/boom":
                raise RuntimeError("boom")

        async def receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(_message: object) -> None:
            return None

        scope = {
            "type": "http",
            "path": path,
            "app": SimpleNamespace(state=SimpleNamespace(runtime=runtime)),
        }
        await RequestLanguageMiddleware(downstream)(scope, receive, send)

    asyncio.run(call("/en"))
    assert observed[-1] == ("en-US", "en-US")
    assert current_output_language() == "zh-CN"
    assert bound_output_language() is None

    state["language"] = "zh-CN"
    asyncio.run(call("/zh"))
    assert observed[-1] == ("zh-CN", "zh-CN")
    assert current_output_language() == "zh-CN"

    state["language"] = "en-US"
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(call("/boom"))
    assert current_output_language() == "zh-CN"
    assert bound_output_language() is None


def test_http_requests_read_saved_language_and_reset_after_response(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = cast(GatewayRuntime, cast(FastAPI, client.app).state.runtime)
    service = runtime.settings_service
    assert service is not None
    monkeypatch.setattr(service, "output_language", lambda: "en-US")

    validation = client.post("/api/v1/alerts", json={}, headers=auth_headers)
    assert validation.status_code == 422
    assert validation.json()["message"].startswith("Some submitted fields failed validation:")

    invalid_symbol = client.post(
        "/api/v1/alerts/acknowledge-all", params={"symbol": "bad!"}, headers=auth_headers
    )
    assert invalid_symbol.status_code == 422
    assert invalid_symbol.json()["message"] == "Invalid symbol."

    monkeypatch.setattr(service, "output_language", lambda: "zh-CN")
    zh = client.post("/api/v1/alerts", json={}, headers=auth_headers)
    assert zh.json()["message"].startswith("提交的内容有字段未通过校验：")
    assert current_output_language() == "zh-CN"


def test_output_language_dependency_prefers_bound_request_language() -> None:
    runtime = cast(
        GatewayRuntime,
        SimpleNamespace(settings_service=SimpleNamespace(output_language=lambda: "zh-CN")),
    )
    assert get_output_language(runtime) == "zh-CN"
    with output_language_context("en-US"):
        assert get_output_language(runtime) == "en-US"
    assert get_output_language(runtime) == "zh-CN"


def test_task_executor_binds_task_language_without_leaking_into_outer_context() -> None:
    runtime = cast(
        Any,
        SimpleNamespace(
            lock=Lock(),
            worker_threads={},
            shutting_down=Event(),
            running_task_id=None,
            tasks={},
            log_service=None,
        ),
    )
    lifecycle = cast(
        Any,
        SimpleNamespace(
            flush_events=lambda: None,
            fail_execution=lambda *_args, **_kwargs: None,
            finish_cancelled_without_report=lambda *_args, **_kwargs: None,
        ),
    )
    task_service = cast(
        Any,
        SimpleNamespace(get_task_request=lambda _task_id: SimpleNamespace(output_language="en-US")),
    )
    observed: list[tuple[str, str | None]] = []

    class Orchestrator:
        def execute(self, _task_service: object, _task_id: str) -> None:
            observed.append((current_output_language(), bound_output_language()))

    executor = TaskExecutor(
        runtime=runtime,
        lifecycle=lifecycle,
        persistence=TaskPersistenceCoordinator(runtime, None),
        task_service=task_service,
    )
    executor.set_orchestrator(Orchestrator())
    with output_language_context("zh-CN"):
        executor.run_execution("task-en")
        assert current_output_language() == "zh-CN"
    assert observed == [("en-US", "en-US")]
    assert bound_output_language() is None


def test_persona_runner_worker_thread_binds_prompt_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = PersonaRunnerService()
    observed: list[str] = []

    def fake_run_with_artifact(
        prompt: PromptBuildResult, **_kwargs: object
    ) -> PersonaExecutionPayload:
        observed.append(current_output_language())
        return PersonaExecutionPayload(data={"persona": prompt.persona})

    monkeypatch.setattr(runner, "run_with_artifact", fake_run_with_artifact)
    prompt = cast(
        PromptBuildResult,
        SimpleNamespace(persona="Technical", output_language="en-US"),
    )
    try:
        result = runner.run_persona(prompt)
    finally:
        runner.shutdown()
    assert result.success is True
    assert observed == ["en-US"]
    assert current_output_language() == "zh-CN"


def test_research_and_sync_workers_bind_request_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = ResearchService(
        repository=cast(Any, SimpleNamespace()),
        cockpit=cast(Any, SimpleNamespace()),
        llm_invoker=cast(Any, SimpleNamespace()),
        model_resolver=lambda: None,
    )
    research_seen: list[tuple[str, str | None]] = []

    def fake_research_worker(_slot: object, _request: object) -> None:
        research_seen.append((current_output_language(), bound_output_language()))

    monkeypatch.setattr(service, "_run_worker_inner", fake_research_worker)
    service._run_worker(
        cast(Any, object()),
        cast(Any, SimpleNamespace(output_language="en-US")),
    )
    assert research_seen == [("en-US", "en-US")]
    assert current_output_language() == "zh-CN"

    sync = SyncJobService(
        macro_service=cast(Any, SimpleNamespace()),
        facts_service=cast(Any, SimpleNamespace()),
        cockpit_service=cast(Any, SimpleNamespace()),
        context_bridge=cast(Any, SimpleNamespace()),
    )
    sync_seen: list[tuple[str, str | None]] = []

    def fake_sync_worker(_slot: object, _language: str) -> None:
        sync_seen.append((current_output_language(), bound_output_language()))

    monkeypatch.setattr(sync, "_run_worker_inner", fake_sync_worker)
    sync._run_worker(cast(Any, object()), "en-US")
    assert sync_seen == [("en-US", "en-US")]
    assert current_output_language() == "zh-CN"
