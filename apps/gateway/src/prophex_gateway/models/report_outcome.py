from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from prophex_gateway.contracts.generated import PlanSetup, ReportOutcomeStatus, TradeDirection


class ReportPlanOutcome(BaseModel):
    """报告选定执行方案的事后确定性 K 线路径核验结果。"""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    symbol: str
    timeframe: str | None = None
    plan_id: str | None = None
    direction: TradeDirection | None = None
    setup: PlanSetup | None = None
    status: ReportOutcomeStatus
    invalidation_before_entry: bool = False
    tp1_reached: bool = False
    entry_zone: str | None = None
    entry_price: str | None = None
    invalidation_level: str | None = None
    tp1_price: str | None = None
    tp2_price: str | None = None
    runner_price: str | None = None
    as_of: datetime | None = None
    evaluated_through: datetime | None = None
    bars_evaluated: int = 0
    entry_triggered_at: datetime | None = None
    resolved_at: datetime | None = None
    latest_price: str | None = None
    realized_r: str | None = None
    blended_realized_r: str | None = None
    blended_split_weights: list[int] | None = None
    unrealized_r: str | None = None
    mfe_r: str | None = None
    mae_r: str | None = None
    note_code: str | None = None
