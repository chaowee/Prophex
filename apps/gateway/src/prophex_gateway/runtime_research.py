"""研究子系统装配胶水：隔离外部宏观源、确定性事实外观、战略基线卡与研究编排。"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from prophex_gateway.config import AppSettings
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.models.technical import DerivativeMarketContext
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chat.search import DeepSeekWebClient
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.macro.macro_service import MacroService
from prophex_gateway.services.macro.macro_store import MacroDataStore
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.context_bridge import ResearchContextBridgeService
from prophex_gateway.services.research.research_service import ResearchService
from prophex_gateway.services.research.strategic_anchor_service import StrategicAnchorService
from prophex_gateway.services.research.sync_job_service import SyncJobService
from prophex_gateway.services.research_facts.research_facts_service import ResearchFactsService
from prophex_gateway.services.trading.watchlist_service import WatchlistService


class _ResearchMarketStore(Protocol):
    def read_window(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]: ...

    def ensure_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        max_pages: int | None = None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool: ...


class _FactsMarketAdapter:
    """将 MarketService 适配为 FactsMarketReader（解包 DerivativesSnapshot.context）。"""

    def __init__(self, market_service: MarketService) -> None:
        self._market = market_service

    def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
        return self._market.live_symbol_ticker(symbol)

    def cached_derivatives_context(self, symbol: str) -> DerivativeMarketContext | None:
        snap = self._market.cached_derivatives_context(symbol)
        return snap.context if snap is not None else None


class _FactsReportAdapter:
    """将 ReportService.list 的摘要页展开为完整 AnalysisReport 供聚合复盘使用。"""

    def __init__(self, report_service: ReportService) -> None:
        self._reports = report_service

    def get(self, report_id: str) -> AnalysisReport:
        return self._reports.get(report_id)

    def list(
        self, *, symbol: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[AnalysisReport]:
        items, _total = self._reports.list(symbol=symbol, limit=limit, offset=offset)
        full: list[AnalysisReport] = []
        for item in items:
            with contextlib.suppress(KeyError):
                full.append(self._reports.get(item.report_id))
        return full


@dataclass
class ResearchSubsystem:
    repository: ResearchRepository
    macro_store: MacroDataStore
    macro_service: MacroService
    facts_service: ResearchFactsService
    anchor_service: StrategicAnchorService
    cockpit_service: ResearchCockpitService
    context_bridge: ResearchContextBridgeService
    research_service: ResearchService
    sync_job_service: SyncJobService

    def initialize(self) -> None:
        self.macro_store.initialize()

    def request_shutdown(self) -> None:
        self.research_service.cancel_all()
        self.sync_job_service.request_shutdown()
        self.macro_service.close_clients()

    def join_workers(self, *, timeout: float = 2.0) -> None:
        self.research_service.join_workers(timeout=timeout)
        self.sync_job_service.join_workers(timeout=timeout)

    def close_store(self) -> None:
        self.macro_service.close_store()

    def shutdown(self) -> None:
        self.request_shutdown()
        self.join_workers()
        self.close_store()


class ResearchRuntimeHost(Protocol):
    settings: AppSettings
    storage: StorageConnections
    proxy_runtime: ProxyRuntime
    binance_client: BinanceClient
    market_data_store: _ResearchMarketStore
    market_service: MarketService
    report_service: ReportService
    report_outcome_service: ReportOutcomeService
    watchlist_service: WatchlistService
    chart_asset_service: ChartAssetService
    alert_service: AlertService
    recognition_service: RecognitionService
    provider_registry_service: DeepSeekProviderClient
    chat_web_client: DeepSeekWebClient
    log_service: LogService


def build_research_subsystem(
    host: ResearchRuntimeHost,
    *,
    model_resolver: Callable[[], DeepSeekModelSettings | None],
) -> ResearchSubsystem:
    repository = ResearchRepository(host.storage)
    macro_store = MacroDataStore(host.settings.paths.macro_database_file)
    macro_service = MacroService(
        macro_store,
        proxy_runtime=host.proxy_runtime,
        log_service=host.log_service,
    )
    facts_service = ResearchFactsService(
        kline_store=host.market_data_store,
        market_service=_FactsMarketAdapter(host.market_service),
        report_service=_FactsReportAdapter(host.report_service),
        outcome_service=host.report_outcome_service,
        decision_reader=repository,
        macro_service=macro_service,
        breadth_client=host.binance_client,
        watchlist_service=host.watchlist_service,
        chart_asset_service=host.chart_asset_service,
        alert_service=host.alert_service,
        recognition_service=host.recognition_service,
    )
    anchor_service = StrategicAnchorService(
        repository,
        market_reader=host.market_service,
        macro_reader=facts_service,
    )
    cockpit_service = ResearchCockpitService(
        facts_service,
        anchor_service,
    )
    context_bridge = ResearchContextBridgeService(
        context_dir=host.settings.paths.research_context_dir,
        repository=repository,
        cockpit=cockpit_service,
        anchors=anchor_service,
        log_service=host.log_service,
    )
    research_service = ResearchService(
        repository=repository,
        cockpit=cockpit_service,
        llm_invoker=host.provider_registry_service,
        model_resolver=model_resolver,
        web_searcher=host.chat_web_client,
        log_service=host.log_service,
    )
    sync_job_service = SyncJobService(
        macro_service=macro_service,
        facts_service=facts_service,
        cockpit_service=cockpit_service,
        context_bridge=context_bridge,
        log_service=host.log_service,
    )
    return ResearchSubsystem(
        repository=repository,
        macro_store=macro_store,
        macro_service=macro_service,
        facts_service=facts_service,
        anchor_service=anchor_service,
        cockpit_service=cockpit_service,
        context_bridge=context_bridge,
        research_service=research_service,
        sync_job_service=sync_job_service,
    )
