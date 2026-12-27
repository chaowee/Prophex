"""外部 SOTA 模型/Agent 双向协作桥契约：确定性事实快照导出与结构化研报/基线导入。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    InvalidationDirection,
    OutputLanguage,
    ResearchLensId,
)
from prophex_gateway.models.research import (
    ResearchComparisonRow,
    StrategicZoneBand,
)


class ResearchContextBundleResponse(BaseModel):
    """零密钥确定性战略事实快照响应（同时落盘为 .md / .json / AGENT-GUIDE.txt）。"""

    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    scope: str
    benchmark_symbol: str
    snapshot_dir: str
    markdown: str
    payload: dict[str, Any] = Field(default_factory=dict)


class ResearchImportSectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=12000)
    cited_card_ids: list[str] = Field(default_factory=list)


class StrategicAnchorImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)
    regime_label: str = Field(default="macro_strategic", max_length=80)
    strategic_bias: DirectionalBias = "neutral"
    thesis: str = Field(min_length=1, max_length=1200)
    key_zones: list[StrategicZoneBand] = Field(default_factory=list)
    upcoming_risk_events: list[str] = Field(default_factory=list)
    invalidation_price: str | None = None
    invalidation_direction: InvalidationDirection | None = None
    invalidation_macro_rule: str | None = None
    invalidation_summary: str = ""
    expires_days: int = Field(default=14, ge=1, le=90)


class ResearchImportRequest(BaseModel):
    """从外部 SOTA 模型或本地 Agent 导回 Prophex 的结构化战略研报载荷。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    executive_summary: str = Field(min_length=1, max_length=4000)
    sections: list[ResearchImportSectionInput] = Field(default_factory=list, max_length=20)
    comparison_table: list[ResearchComparisonRow] = Field(default_factory=list, max_length=30)
    counter_evidence: list[str] = Field(default_factory=list, max_length=20)
    anchor: StrategicAnchorImportInput | None = None
    source_model: str = Field(default="External SOTA", min_length=1, max_length=80)
    symbol: str | None = None
    lens: ResearchLensId = "panoramic_macro"
    question: str | None = Field(default=None, max_length=600)
    output_language: OutputLanguage = "zh-CN"
    activate_anchor: bool = False
