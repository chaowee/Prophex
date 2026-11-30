"""422 校验信封的用户面句子：按当前语言取，字段名保持英文原样。"""

from __future__ import annotations

from typing import Any

from prophex_gateway.app import _validation_display_message


def test_validation_message_names_fields_in_the_request_language() -> None:
    errors: list[dict[str, Any]] = [
        {"loc": ("body", "system", "gateway_sync_interval_seconds")},
        {"loc": ("body", "model", "api_key")},
        {"loc": ("query",)},
    ]
    zh = _validation_display_message(errors, "zh-CN")
    assert zh == (
        "提交的内容有字段未通过校验：system.gateway_sync_interval_seconds、model.api_key、请求整体"
    )
    en = _validation_display_message(errors, "en-US")
    assert en == (
        "Some submitted fields failed validation: "
        "system.gateway_sync_interval_seconds, model.api_key, the request as a whole."
    )


def test_validation_message_is_idempotent_across_duplicate_fields() -> None:
    errors: list[dict[str, Any]] = [
        {"loc": ("body", "model", "model")},
        {"loc": ("body", "model", "model")},
    ]
    zh = _validation_display_message(errors, "zh-CN")
    assert zh == "提交的内容有字段未通过校验：model.model"
