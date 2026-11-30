"""角色指令取不到时要交回双语分层，不许塞一句写死的英文。

`orchestrator_personas._resolve_user_instruction` 的 docstring 写着"未注入或缺失时返回 None
（由 build 回退默认）"，而实现只在"未注入"那一支照做：`SettingsService` 在、而角色查不到时，
它返回 `f"You are the {persona} persona."`。那是一句英文兜底，会在中文分析里替用户换一种语言，
也绕开了提示词那套刻意分开两份语言的分层。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor


def _resolve(role: object | None) -> str | None:
    settings_service = SimpleNamespace(prompt_role=lambda persona, language: role)
    service = SimpleNamespace(_settings_service=settings_service)
    return AnalysisPersonaExecutor._resolve_user_instruction(
        cast(AnalysisPersonaExecutor, service), "Technical", "zh-CN"
    )


def test_a_missing_role_falls_back_to_the_language_default() -> None:
    # None 才是契约：`build` 拿它去取 `_DEFAULT_USER_INSTRUCTION[language]`。
    assert _resolve(None) is None


def test_a_configured_role_is_still_used_verbatim() -> None:
    # 反方向：不能靠"永远返回 None"通过上一条——代码里那一份角色指令必须照用。
    # 读的是 `default_template`：模板由代码拥有，`PromptTemplateSettings` 里没有 `template`
    # 这个第二份文本（见 `models/settings.py` 的说明）。
    assert _resolve(SimpleNamespace(default_template="你是技术分析师。")) == "你是技术分析师。"


def test_no_service_injected_behaves_the_same_way() -> None:
    service = SimpleNamespace(_settings_service=None)

    assert (
        AnalysisPersonaExecutor._resolve_user_instruction(
            cast(AnalysisPersonaExecutor, service), "Technical", "zh-CN"
        )
        is None
    )
