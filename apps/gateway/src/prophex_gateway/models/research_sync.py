"""战略研究后台同步任务（宏观源 / 全市场广度 / 日线全历史补齐）契约模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.models.research import (
    DailyHistoryFillResponse,
    MacroSourceStatusItem,
    MarketBreadthSummary,
)

ResearchSyncJobKind = Literal["macro", "breadth", "daily_history"]
ResearchSyncJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ResearchSyncJobStage = Literal[
    "queued", "catalog", "daily", "macro_source", "daily_history", "done"
]
ResearchSyncJobSourceStatus = Literal["pending", "running", "ok", "skipped", "error", "cancelled"]


class ResearchSyncJobProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: int = 0
    total: int = 0


class ResearchSyncJobSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    status: ResearchSyncJobSourceStatus
    detail: str | None = None
    error_code: str | None = None


class ResearchSyncJobResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    macro_sources: list[MacroSourceStatusItem] | None = None
    breadth: MarketBreadthSummary | None = None
    daily_history: DailyHistoryFillResponse | None = None


class ResearchSyncJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ResearchSyncJobKind
    symbol: str | None = None
    force: bool = False


class ResearchSyncJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    kind: ResearchSyncJobKind
    symbol: str | None = None
    force: bool = False
    status: ResearchSyncJobStatus
    stage: ResearchSyncJobStage
    detail: str | None = None
    progress: ResearchSyncJobProgress = Field(default_factory=ResearchSyncJobProgress)
    sources: list[ResearchSyncJobSource] = Field(default_factory=list)
    result: ResearchSyncJobResult | None = None
    error_code: str | None = None
    error_detail: str | None = None
    started_at: datetime
    updated_at: datetime
