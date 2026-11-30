"""工具 schema 的 golden：改 schema 必须显式更新 fixtures 并说明理由。"""

from __future__ import annotations

import json
from pathlib import Path

from prophex_gateway.services.chat.tool_schemas import chat_tool_schemas

FIXTURES = Path(__file__).parent / "fixtures"


def test_tool_schemas_match_the_golden_json() -> None:
    for web_enabled, name in ((False, "off"), (True, "on")):
        expected = json.loads((FIXTURES / f"tool_schemas.{name}.json").read_text(encoding="utf-8"))
        assert chat_tool_schemas(web_enabled=web_enabled) == expected
