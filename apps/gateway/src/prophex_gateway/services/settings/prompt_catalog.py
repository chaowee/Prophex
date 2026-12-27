"""角色提示词的代码默认表与编辑校验。"""

from __future__ import annotations

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.settings import PromptTemplateSettings
from prophex_gateway.services.settings.prompt_templates import (
    _prompt_template_specs_for_language,
    chat_prompt_template_specs,
)
from prophex_gateway.services.settings.settings_payload import build_prompt_templates_from_specs


class PromptTemplateCatalog:
    """按语言生成由代码拥有的角色提示词，并识别载荷里与默认值不同的模板。"""

    def code_templates(self, language: str) -> list[PromptTemplateSettings]:
        """九个角色提示词的**唯一来源**：代码里的默认表。

        这一格只有一条路：代码里的默认表按 `language` 取对应那份语言表。读库、读传入载荷、
        "未改动就升级"那三条路服务的是"用户可以编辑"，编辑能力取消后它们全部失去理由——
        库里的副本只会与代码漂，而"未改动就升级"那套机制存在的意义就是追这个漂。
        """
        return build_prompt_templates_from_specs(
            _prompt_template_specs_for_language(normalize_output_language(language))
            + chat_prompt_template_specs(language)
        )

    def changed_template_ids(
        self, incoming: list[PromptTemplateSettings], language: str
    ) -> list[str]:
        """载荷里的模板若与代码默认值不同，返回被改动的 template_id。"""
        if not incoming:
            return []
        expected = {item.template_id: item for item in self.code_templates(language)}
        return sorted(
            item.template_id
            for item in incoming
            if expected.get(item.template_id) is None
            or item.default_template != expected[item.template_id].default_template
        )
