"""报告输入溯源、画布证据台账与确定性识别结构快照模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.contracts.generated import (
    DegradationKind,
    IndicatorMode,
    IndicatorPresetId,
)


class ReportChartContentAccount(BaseModel):
    """这一次分析收到的图表内容账：图上只有手画资产。"""

    model_config = ConfigDict(extra="ignore")

    total: int = 0


class ReportBackgroundProvenance(BaseModel):
    """按周期的客观背景读数来源；`as_of` 是那一档末根已收盘 K 的时间。"""

    model_config = ConfigDict(extra="ignore")

    timeframe: str
    roles: list[str] = Field(default_factory=list)
    as_of: str | None = None
    data_source: str = "live"


class ReportDegradation(BaseModel):
    """输入降级与内容降级分开记：前者是模型少拿到数据，后者是输出被兜底。"""

    model_config = ConfigDict(extra="ignore")

    stage_id: str
    kind: DegradationKind
    reason: str | None = None
    missing_sources: int = 0
    wait_ms: int | None = None
    timeframe: str | None = None


CanvasReadoutKind = Literal["fibonacci", "geometry", "none"]
CanvasReadoutStatus = Literal["ok", "partial", "unavailable"]
CanvasCitationVia = Literal["structured", "evidence"]


class ReportCanvasCitation(BaseModel):
    """哪个角色引用了这条画布资产，以及引用来自结构化字段还是 evidence 文本。"""

    model_config = ConfigDict(extra="ignore")

    persona: str
    via: list[CanvasCitationVia] = Field(default_factory=list)


class ReportCanvasEvidenceEntry(BaseModel):
    """一条画布资产的确定性读数状态 + 紧凑摘要 + 角色引用。

    它**不复制** readout 的原始 anchors/values；完整读数仍在 `report_inputs`。这里只回答
    “画的是哪条资产、几个锚点、读到了什么一句话、是不是投影、哪个角色明确引用过”。
    `readout_summary` 是后端按族生成的确定性短句；没有稳定概括的族保持 `None`，
    UI 只显示读数状态/原因，不编第二句话。
    """

    model_config = ConfigDict(extra="ignore")

    asset_id: str
    kind: str
    readout: CanvasReadoutKind = "none"
    readout_status: CanvasReadoutStatus | None = None
    unavailable_reason: str | None = None
    projected: bool = False
    time_span_collapsed: bool = False
    anchor_count: int = 0
    note: str | None = None
    reference_price: str | None = None
    range_text: str | None = None
    readout_summary: str | None = None
    citations: list[ReportCanvasCitation] = Field(default_factory=list)


class ReportCanvasEvidence(BaseModel):
    """报告里的画布证据台账；没有引用不等于没有读数。"""

    model_config = ConfigDict(extra="ignore")

    entries: list[ReportCanvasEvidenceEntry] = Field(default_factory=list)
    uncited_asset_ids: list[str] = Field(default_factory=list)


class ReportRecognizedStructureEntry(BaseModel):
    """本次分析主周期由本地确定性引擎扫描注入的结构或价格带共振摘要（非用户手绘画布）。"""

    model_config = ConfigDict(extra="ignore")

    item_id: str
    category: str
    family: str
    direction: str
    state: str | None = None
    title: str
    freshness_label: str | None = None
    bars_ago: int = 0
    score: float | None = None
    reference_price: str | None = None
    confluence_note: str | None = None


class ReportInputProvenance(BaseModel):
    """报告的制作溯源：这一次分析实际收到了什么。"""

    model_config = ConfigDict(extra="ignore")

    primary_timeframe: str | None = None
    reference_timeframes: list[str] = Field(default_factory=list)
    #: 这一次 TP2 读的那一档；请求没给时是默认表推导出来的值。
    objective_timeframe: str | None = None
    indicator_mode: IndicatorMode | None = None
    indicator_preset: IndicatorPresetId | None = None
    indicators_used: list[str] = Field(default_factory=list)

    technical_input_keys: list[str] = Field(default_factory=list)
    chart_content: ReportChartContentAccount = Field(default_factory=ReportChartContentAccount)
    backgrounds: list[ReportBackgroundProvenance] = Field(default_factory=list)
    degradations: list[ReportDegradation] = Field(default_factory=list)
    #: 每条手画资产的读数状态与角色引用；旧报告没有 → 空。
    canvas_evidence: ReportCanvasEvidence = Field(default_factory=ReportCanvasEvidence)
    #: 主周期确定性引擎扫描注入的结构与共振带；旧报告未记录时为 None，空列表表示本次未扫出高置信度结构。
    recognized_structures: list[ReportRecognizedStructureEntry] | None = None
    #: 本次分析是否注入了生效中的战略基线卡，或在启动瞬间触线自动停用。
    strategic_anchor_id: str | None = None
    strategic_anchor_title: str | None = None
    strategic_anchor_invalidated_reason: str | None = None
