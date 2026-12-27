"""报告输入快照：一次分析在保存报告那一刻**共享给模型的数据块**。

它不是报告正文，也不是可回放的 prompt：只保存请求配置、画布资产与读数、市场/技术事实、
参考周期摘要、确定性方案与当时的引用卡片。完整 K 线序列、prompt、供应商回包、
`prior_persona_summaries` 和报告成品字段都不在这里。旧报告没有快照就是没有，不补造。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    HistoricalReferenceCard,
    MarketFactsBlock,
    TechnicalFactsPromptBlock,
)
from prophex_gateway.models.tasks import PositionInputs, WorkflowConfig

ReportInputUnavailableReason = Literal["not_captured", "unreadable"]


class ReportInputSnapshot(BaseModel):
    """一份报告的共享输入快照；`extra="ignore"` 让未来新增块不破坏旧读取。"""

    model_config = ConfigDict(extra="ignore")

    #: 快照形状版本；块形状变化时递增，读取侧按它决定怎么解释。v3 为统一指标附录形状；
    #: v1/v2 快照照旧读得出来。
    schema_version: Literal[1, 2, 3] = 3
    report_id: str
    task_id: str
    symbol: str
    output_language: OutputLanguage = "zh-CN"
    #: 这份快照是随报告哪一版保存的（报告的 `updated_at`）。
    captured_at: datetime
    #: 本次主快照末根已收盘 K 的时间；没有 K 线时为 None。
    as_of: datetime | None = None

    timeframe: str
    reference_timeframes: list[str] = Field(default_factory=list)
    objective_timeframe: str | None = None
    workflow: WorkflowConfig
    reference_report_id: str | None = None
    position_inputs: PositionInputs | None = None
    risk_per_trade: str | None = None

    #: 与 `chart_content` 同形的四键资产 + 两族派生读数；不另存样式/可见性。
    chart_content: list[dict[str, Any]] = Field(default_factory=list)
    fibonacci_readouts: list[dict[str, Any]] = Field(default_factory=list)
    geometry_readouts: list[dict[str, Any]] = Field(default_factory=list)

    #: 模型实际看到的 5. 市场事实块（含按周期 backgrounds）与 6. 技术附录块。
    market_facts: MarketFactsBlock
    technical_facts: TechnicalFactsPromptBlock
    #: 参考周期的紧凑摘要（不是完整参考快照）。
    reference_timeframe_summaries: list[dict[str, Any]] = Field(default_factory=list)

    #: 这次分析的系统侧确定性结论（评估、价位、候选、plan_map、箱体结构、多周期）。
    deterministic_analysis: DeterministicAnalysisBundle
    market_regime_summary: dict[str, Any] | None = None
    #: C 若引用了 B，这里存的是 B 当时看到的那张有界卡片，不存 A 的报告。
    reference_card: HistoricalReferenceCard | None = None


class ReportInputsResponse(BaseModel):
    """读取接口的诚实状态：没有快照和快照损坏分开说，不混成 404。"""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    available: bool
    snapshot: ReportInputSnapshot | None = None
    unavailable_reason: ReportInputUnavailableReason | None = None
