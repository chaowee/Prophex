from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread, current_thread
from typing import Callable, Literal, cast

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import (
    _process_start_marker,
    acquire_gateway_lock,
    release_gateway_lock,
)
from prophex_gateway.models.common import StatusCode
from prophex_gateway.models.recognition import RecognitionScale, RecognitionScanResponse
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.models.system import (
    DiscoveryRecord,
    NetworkReconnectResponse,
    ReadinessStatus,
    RuntimeStatus,
)
from prophex_gateway.models.technical import IndicatorMode, IndicatorSpec
from prophex_gateway.runtime_research import ResearchSubsystem, build_research_subsystem
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.alerts.crossing import (
    ClosedCandleSample,
    parse_closed_candle_samples,
)
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.persona_runner_service import PersonaRunnerService
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.compaction import ChatCompactionService, ChatModelSummarizer
from prophex_gateway.services.chat.provider import DeepSeekChatClient
from prophex_gateway.services.chat.run_params import ChatRunParamsResolver
from prophex_gateway.services.chat.search import DeepSeekWebClient
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.tools import ChatToolRegistry
from prophex_gateway.services.chat.turn_bus import ChatEventBroker, ChatTurnRegistry
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.ui_preferences_service import UiPreferenceService
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.binance_vision_archive import BinanceVisionArchiveClient
from prophex_gateway.services.market.derivatives_warmup import DerivativesWarmupService
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_storage_service import MarketStorageService
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS, last_closed_epoch
from prophex_gateway.services.market_store.derivative_store import DerivativeDataStore
from prophex_gateway.services.market_store.store import MarketDataStore
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.chat_prompt import ChatPromptSource
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService
from prophex_gateway.services.system.readiness_service import ReadinessService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.technical.indicator_catalog import resolve_indicator_preferences
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService
from prophex_gateway.services.trading.watchlist_service import WatchlistService

logger = logging.getLogger(__name__)


class GatewayRuntime:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        # 所有上游 client（行情、DeepSeek、Chat、Search）共用这一份代理解析；
        # 重连时先 refresh 它，再由各 client 用同一计划重建连接。
        self.proxy_runtime = ProxyRuntime()
        self.started_at = datetime.now(timezone.utc)
        self.log_service = LogService(
            settings.paths.log_file,
            max_bytes=settings.log_max_bytes,
            max_backup_count=settings.log_max_backup_count,
        )
        self.storage = SQLiteStorage(settings.paths.database_file, log_service=self.log_service)
        self.ui_preference_service = UiPreferenceService(self.storage, self.log_service)
        self.chart_asset_service = ChartAssetService(self.storage)
        self.event_bus = EventBus(self.storage)
        self.task_service = TaskService(
            event_bus=self.event_bus,
            log_service=self.log_service,
            storage=self.storage,
            auto_start_monitor=False,
        )
        self.technical_analysis_service = TechnicalAnalysisService()
        self.deterministic_analysis_service = DeterministicAnalysisService()
        self.prompt_builder_service = PromptBuilderService()
        self.provider_registry_service = DeepSeekProviderClient(
            settings, proxy_runtime=self.proxy_runtime
        )
        self.persona_runner_service = PersonaRunnerService(
            executor_max_workers=settings.persona_executor_max_workers,
            queue_size=settings.persona_max_queue_size,
            cache_ttl_seconds=settings.persona_cache_ttl_seconds,
            cache_max_entries=settings.persona_cache_max_entries,
            log_service=self.log_service,
        )
        self.position_service = PositionService()
        self.pop_validator_service = PopValidatorService()
        self.report_assembler_service = ReportAssemblerService()
        self.report_service = ReportService(self.storage)
        self.binance_client = BinanceClient(
            base_url=settings.binance_base_url,
            spot_base_url=settings.binance_spot_base_url,
            request_weight_budget_per_minute=settings.binance_request_weight_budget_per_minute,
            proxy_runtime=self.proxy_runtime,
        )
        self.market_data_store = MarketDataStore(
            settings.paths.market_data_dir,
            self.binance_client,
            max_pages_per_request=settings.candle_cache_max_pages_per_request,
            auto_fill_limit=settings.candle_auto_fill_limit,
            log_service=self.log_service,
        )
        self.binance_vision_archive = BinanceVisionArchiveClient(
            self.market_data_store,
            base_url=settings.binance_archive_base_url,
            proxy_runtime=self.proxy_runtime,
            log_service=self.log_service,
            now_ms=lambda: self.market_data_store.now(),
        )
        self.derivative_data_store = DerivativeDataStore(self.market_data_store.database)
        self.market_service = MarketService(
            task_service=self.task_service,
            log_service=self.log_service,
            binance_client=self.binance_client,
            report_service=self.report_service,
            event_bus=self.event_bus,
            market_data_store=self.market_data_store,
            derivative_store=self.derivative_data_store,
        )
        self.market_stream_service = MarketStreamService(
            self.market_service,
            stream_url=settings.binance_stream_url,
            log_service=self.log_service,
            proxy_runtime=self.proxy_runtime,
            max_clients=settings.max_stream_clients,
        )
        self.alert_service = AlertService(
            self.storage,
            live_price_reader=lambda symbol: self.market_service.live_symbol_ticker(symbol).get(
                "price"
            ),
            anchored_vwap_reader=self._resolve_anchored_vwap_price,
            closed_candles_reader=self._read_closed_candles_since,
            on_streams_changed=self.market_stream_service.notify_internal_subscriptions_changed,
            on_alert_triggered=lambda alert: self.market_stream_service.broadcast_event(
                {
                    "type": "alert_triggered",
                    "alert": alert.model_dump(mode="json"),
                    "event_at": datetime.now(timezone.utc).isoformat(),
                }
            ),
            log_service=self.log_service,
        )
        self.chart_asset_service.set_lifecycle_callbacks(
            on_updated=self.alert_service.sync_asset_updated,
            on_deleted=self.alert_service.soft_delete_by_asset,
            on_restored=self.alert_service.restore_by_asset_paused,
        )
        self.market_stream_service.set_frame_listener(self.alert_service.handle_stream_event)
        self.market_stream_service.set_reconnect_gap_listener(
            lambda symbol: (
                None if not self.alert_service.evaluate_startup_gaps(symbol=symbol) else None
            )
        )
        self.watchlist_service = WatchlistService(self.storage, self.market_service)
        self.derivatives_warmup_service = DerivativesWarmupService(
            watchlist_symbols=self.watchlist_service.list_symbols,
            warm_symbol_fn=self.market_service.warm_derivatives,
            market_source_state=self.market_service.current_live_source,
            is_backed_off=lambda: self.market_service.refresh_backoff_retry_after() is not None,
            log_service=self.log_service,
        )
        # 显式下载：库与自选都在这儿才有，所以装配点也在这儿（依赖由类型协议声明）。
        # 行情源状态单独传入：自选列表离线仍可读，下载闸门不能再靠"列表会不会抛错"。
        self.market_download_service = MarketDownloadService(
            self.market_data_store,
            self.watchlist_service,
            market_source_state=self.market_service.current_live_source,
            market_error_reason=self.market_service.last_refresh_error,
            derivatives_warmer=self.derivatives_warmup_service.warm_symbol,
            archive_prefetcher=self.binance_vision_archive,
            log_service=self.log_service,
        )
        # 行情库的容量读数与显式清理：与下载服务分开（取数/闸门/文件删除是三类职责）。
        self.market_storage_service = MarketStorageService(
            self.market_data_store,
            self.watchlist_service,
            in_flight_symbols=self._in_flight_market_symbols,
            log_service=self.log_service,
            on_deleted=self.storage.delete_report_plan_outcomes_for_symbol,
        )
        # 按周期的客观事实：面板与分析编排共用同一份缓存。
        self.objective_facts_service = ObjectiveFactsService(self.market_service)
        self.recognition_service = RecognitionService(now_ms=lambda: self.market_data_store.now())
        self.report_outcome_service = ReportOutcomeService(
            self.market_data_store,
            live_price_reader=lambda symbol: self.market_service.live_symbol_ticker(symbol).get(
                "price"
            ),
            now_ms=lambda: self.market_data_store.now(),
            outcome_cache=self.storage,
        )
        # Chat：不依赖设置的件在装配期就位；依赖设置的（工具注册表的
        # 凭据解析、agent loop 的参数源）在 startup 里 settings_service 就绪后接上。
        self.chat_attachments = ChatAttachmentService(self.storage, self.settings.paths.state_dir)
        self.chat_store = ChatSessionStore(
            self.storage, attachment_data_urls=self.chat_attachments.data_urls
        )
        self.chat_turn_registry = ChatTurnRegistry()
        self.chat_event_broker = ChatEventBroker()
        self.chat_provider_client = DeepSeekChatClient(proxy_runtime=self.proxy_runtime)
        self.chat_web_client = DeepSeekWebClient(proxy_runtime=self.proxy_runtime)
        self.chat_prompt_source = ChatPromptSource()
        self.research: ResearchSubsystem = build_research_subsystem(
            self, model_resolver=self._research_model_settings
        )
        self.research_repository = self.research.repository
        self.report_service.set_decision_reader(self.research_repository)
        self.report_service.set_on_deleted(self._on_report_deleted)
        self.analysis_orchestrator_service = AnalysisOrchestratorService(
            market_service=self.market_service,
            technical_analysis_service=self.technical_analysis_service,
            deterministic_analysis_service=self.deterministic_analysis_service,
            chart_asset_service=self.chart_asset_service,
            objective_facts_service=self.objective_facts_service,
            prompt_builder_service=self.prompt_builder_service,
            persona_runner_service=self.persona_runner_service,
            position_service=self.position_service,
            pop_validator_service=self.pop_validator_service,
            report_assembler_service=self.report_assembler_service,
            report_service=self.report_service,
            report_outcome_service=self.report_outcome_service,
            recognition_service=self.recognition_service,
            strategic_anchor_service=self.research.anchor_service,
            log_service=self.log_service,
        )
        self.task_service.set_orchestrator(self.analysis_orchestrator_service)
        self.chat_tool_registry: ChatToolRegistry | None = None
        self.chat_agent_loop: ChatAgentLoop | None = None
        self._background_threads: list[Thread] = []
        self._gateway_lock: Path | None = None
        self.discovery: DiscoveryRecord | None = None
        self.settings_service: SettingsService | None = None
        self.readiness_service: ReadinessService | None = None
        self.diagnostics_service: DiagnosticsService | None = None
        self.diagnostics_export_service: DiagnosticsExportService | None = None
        self._server_exit_trigger: Callable[[], None] | None = None
        self._is_shut_down = False

    def set_server_exit_trigger(self, trigger: Callable[[], None]) -> None:
        self._server_exit_trigger = trigger

    def request_server_exit(self) -> bool:
        if self._server_exit_trigger is None:
            return False
        # 先向在途 SSE / 行情流发送收口哨兵，打破 Uvicorn 等待 HTTP 流结束才能进 lifespan 的环形死锁。
        self.chat_turn_registry.cancel_all()
        self.chat_event_broker.close_all()
        self.research.request_shutdown()
        self.market_stream_service.stop()
        self.alert_service.shutdown()
        self._server_exit_trigger()
        return True

    def startup(self) -> None:
        # 运行锁是第一件事：同一 state 目录同时只允许一个网关写库。dev 与 managed
        # 共库时由它互斥（见 serve.py 对 GatewayLockError 的处理）。
        self._is_shut_down = False
        self._gateway_lock = acquire_gateway_lock(self.settings.paths.state_dir)
        try:
            self._startup_locked()
        except BaseException:
            self.shutdown()
            raise

    def _startup_locked(self) -> None:
        self.log_service.initialize()
        database_file = self.settings.paths.database_file
        # 首次运行的判据必须在 SQLite 建文件之前取：之后的 startup 都会看到文件存在。
        fresh_workspace = not database_file.exists() or database_file.stat().st_size == 0
        self.storage.initialize()
        self.research.initialize()
        self.task_service.start_monitor()
        self.watchlist_service.initialize(fresh_workspace)
        migration_state = self.storage.get_migration_state()
        self.settings_service = settings_service = SettingsService(
            self.storage, self.settings, log_service=self.log_service
        )
        self.settings_service.initialize()
        self.task_service.set_settings_service(self.settings_service)
        self.analysis_orchestrator_service.set_settings_service(self.settings_service)
        self.analysis_orchestrator_service.set_global_timeout(
            self.settings_service.workflow_defaults().analysis_global_timeout_seconds
        )
        self.provider_registry_service.update_request_timeout(
            float(self.settings_service.workflow_defaults().provider_request_timeout_seconds)
        )
        self.persona_runner_service.configure(
            settings_service=self.settings_service,
            provider_registry=self.provider_registry_service,
            prompt_builder=self.prompt_builder_service,
        )
        self.readiness_service = ReadinessService(
            app_settings=self.settings,
            settings_service=self.settings_service,
            provider_registry_service=self.provider_registry_service,
            market_service=self.market_service,
            log_service=self.log_service,
        )
        self.diagnostics_service = DiagnosticsService(
            settings_service=self.settings_service,
            readiness_service=self.readiness_service,
            state_dir=str(self.settings.paths.state_dir),
            migration_state=migration_state,
            database_file=str(self.settings.paths.database_file),
            log_file=str(self.settings.paths.log_file),
            stream_delivery=self.market_stream_service,
            proxy_runtime=self.proxy_runtime,
            storage=self.storage,
            market_error_source=self.market_service.last_refresh_error,
        )
        self.diagnostics_export_service = DiagnosticsExportService(
            self.settings,
            self.settings_service,
            self.log_service,
        )
        self.market_stream_service.set_internal_streams_provider(
            self.alert_service.internal_streams
        )
        self.market_stream_service.start()
        # Chat 装配的后半段（settings_service 已就绪）：工具注册表、agent loop，
        # 以及崩溃遗留 open turn 的启动收口。
        assert self.settings_service is not None
        self.chat_tool_registry = ChatToolRegistry(
            market_service=self.market_service,
            market_data_store=self.market_data_store,
            chart_asset_service=self.chart_asset_service,
            report_service=self.report_service,
            report_outcome_service=self.report_outcome_service,
            recognition_service=self.recognition_service,
            alert_service=self.alert_service,
            watchlist_service=self.watchlist_service,
            position_service=self.position_service,
            objective_facts_service=self.objective_facts_service,
            technical_analysis_service=self.technical_analysis_service,
            research_facts_service=self.research.facts_service,
            research_document_reader=self.research.research_service,
            web_client=self.chat_web_client,
            web_credential_resolver=self._chat_web_credentials,
            chart_indicators_resolver=self._resolve_chat_indicators,
            language_resolver=self.current_language,
        )
        self.chat_agent_loop = ChatAgentLoop(
            store=self.chat_store,
            registry=self.chat_turn_registry,
            broker=self.chat_event_broker,
            chat_client=self.chat_provider_client,
            tool_executor=self.chat_tool_registry,
            compaction=ChatCompactionService(
                store=self.chat_store,
                summarizer=ChatModelSummarizer(
                    self.chat_provider_client, self._chat_web_credentials
                ),
            ),
            settings_source=ChatRunParamsResolver(self.settings_service),
            reference_loader=self.chat_tool_registry,
            prompt_source=self.chat_prompt_source,
            log_service=self.log_service,
            attachment_service=self.chat_attachments,
            language_source=lambda: settings_service.get().system.language,
        )
        # 事件格式门：库来自更新的网关时拒绝启动，不能读一半历史。
        self.chat_store.assert_supported_format()
        swept = self.chat_attachments.sweep_orphans()
        if swept:
            self.log_service.info(
                "gateway.chat", f"Swept {swept} orphaned chat attachment(s) at startup"
            )
        for session_id, turn_id in self.chat_store.close_interrupted_turns():
            self.log_service.warning(
                "gateway.chat",
                f"Interrupted chat turn closed at startup: session={session_id} turn={turn_id}",
            )
        # 图表请求不再在请求线程里补刷行情快照（见 MarketService.get_chart_window），
        # 所以这条后台线必须在这儿起来：快照否则会停在启动那一刻，最新的那一屏被闸门稳定拒掉。
        self.market_service.start_snapshot_refresher()
        self.derivatives_warmup_service.start()
        self.task_service.restore_unfinished_tasks()
        self._start_background_thread(self._run_background_full_probe)
        self.readiness_service.start_probe_beat()
        self.discovery = DiscoveryRecord(
            host=self.settings.host,
            port=self.settings.port,
            base_url=f"http://{self.settings.host}:{self.settings.port}",
            token=self.settings.token,
            version=self.settings.version,
            state_dir=str(self.settings.paths.state_dir),
            discovery_file=str(self.settings.paths.discovery_file),
            pid=os.getpid(),
            process_marker=_process_start_marker(os.getpid()),
            started_at=self.started_at,
        )
        self._write_discovery_record()
        self.log_service.info("gateway.runtime", "Runtime started")

    def status(self) -> RuntimeStatus:
        migration_state = self.storage.get_migration_state()
        readiness_status: ReadinessStatus
        if self.diagnostics_service is not None:
            readiness_status = self.diagnostics_service.build_summary().overall_status
        else:
            self.log_service.warning(
                "gateway.runtime", "diagnostics_service not initialized, falling back to 'unknown'"
            )
            readiness_status = "unknown"
        runtime_mode = self._default_runtime_mode()

        # Map overall status to status_code
        status_code: StatusCode | None = None
        if readiness_status == "ok":
            status_code = StatusCode.RUNTIME_OK
        elif readiness_status == "attention":
            status_code = StatusCode.RUNTIME_ATTENTION
        elif readiness_status == "fail":
            status_code = StatusCode.RUNTIME_FAIL

        return RuntimeStatus(
            app_name=self.settings.app_name,
            version=self.settings.version,
            environment=self.settings.environment,
            runtime_mode=cast(Literal["live", "unknown"], runtime_mode),
            readiness_status=readiness_status,
            started_at=self.started_at,
            state_dir=str(self.settings.paths.state_dir),
            discovery_file=str(self.settings.paths.discovery_file),
            database_file=str(self.settings.paths.database_file),
            schema_version=migration_state.version,
            migration_status=migration_state.status,
            token_required=True,
            status_code=status_code,
        )

    def current_language(self) -> str:
        """首帧 index.html 注入的界面语言；设置服务尚未就绪时按默认中文。"""
        settings_service = self.settings_service
        return "zh-CN" if settings_service is None else settings_service.output_language()

    def scan_recognition(
        self,
        *,
        symbol: str,
        timeframe: str,
        scale: RecognitionScale = "standard",
        language: str = "zh-CN",
    ) -> RecognitionScanResponse:
        """读取本地已存 K 线窗口并执行确定性结构与形态扫描（不发任何上游请求）。"""
        try:
            fact = self.market_service.build_fact_snapshot(symbol, timeframe)
            candles = list(fact.snapshot.candles)
        except ValueError:
            candles = []
        _, extra_specs = self._resolve_chat_indicators()
        raw_live = self.market_service.live_symbol_ticker(symbol).get("price")
        live_price = float(raw_live) if raw_live else None
        return self.recognition_service.scan(
            symbol=symbol,
            timeframe=timeframe,
            candles=candles,
            scale=scale,
            language=language,
            extra_indicators=extra_specs,
            live_price=live_price,
        )

    def reconnect_upstreams(self) -> NetworkReconnectResponse:
        """用户显式重连：立刻重读系统代理并重新取证。

        client 池按代理代际自动换代（见 `HttpClientPool`）；这里强刷计划并无条件
        换代，流与 client 随之立刻重建。行情取证是单飞的：共享在途尝试或立即发起
        一次单次尝试（快照端点不自带重试——用户自己就是重试）。唯一能拦取证的是
        上游限流冷却（429/418），其剩余秒数随响应返回，由诊断行如实显示。
        """
        previous = self.proxy_runtime.current()
        plan = self.proxy_runtime.refresh()
        egress_changed = plan.egress_fingerprint != previous.egress_fingerprint
        market = self.market_service.reconnect()
        if market.status == "ok":
            self.alert_service.evaluate_startup_gaps()
        self.market_stream_service.request_reconnect()
        model_status = "not_probed"
        model_error: str | None = None
        if self.readiness_service is not None:
            probe = self.readiness_service.probe_model_connectivity()
            model_status = probe.runtime_status
            model_error = probe.error_message
        self.log_service.info(
            "gateway.network",
            "Upstreams reconnected "
            f"proxy={plan.display or 'direct'} egress_changed={egress_changed} "
            f"market={market.status} model={model_status}",
        )
        return NetworkReconnectResponse(
            proxy=plan.display or "direct",
            proxy_generation=plan.generation,
            egress_changed=egress_changed,
            market_status=market.status,
            market_detail=market.detail,
            market_retry_after_seconds=self.market_service.refresh_backoff_retry_after(),
            model_status=model_status,
            model_error=model_error,
        )

    def _resolve_anchored_vwap_price(self, asset_id: str, timeframe: str) -> str | None:
        asset = self.chart_asset_service.get_asset(asset_id)
        if asset is None or asset.kind != "anchored_vwap":
            return None
        fact = self.market_service.build_fact_snapshot(asset.symbol, timeframe)
        if fact.snapshot is None:
            return None
        readouts = geometry_readouts_for(
            [asset.model_dump(mode="json")],
            snapshot=fact.snapshot,
            current_price=self.market_service.live_symbol_ticker(asset.symbol).get("price"),
        )
        if not readouts:
            return None
        values = readouts[0].get("values")
        vwap_val = values.get("vwap_price") if isinstance(values, dict) else None
        return str(vwap_val) if isinstance(vwap_val, str) and vwap_val else None

    def _in_flight_market_symbols(self) -> dict[str, str]:
        active = dict(self.market_download_service.in_flight_symbols())
        active.update(self.research.sync_job_service.active_daily_history_symbols())
        return active

    def _research_model_settings(self) -> DeepSeekModelSettings | None:
        return None if self.settings_service is None else self.settings_service.get_internal().model

    def _on_report_deleted(self, report_id: str) -> None:
        self.alert_service.on_report_deleted(report_id)
        self.research_repository.delete_report_decision(report_id)

    def _chat_web_credentials(self) -> tuple[str, str] | None:
        """Search/Fetch 与摘要共用的凭据解析：分析模型的 key/base_url（chat 不单独配置）。"""
        settings_service = self.settings_service
        if settings_service is None:
            return None
        model_settings = settings_service.get_internal().model
        if model_settings.api_key is None:
            return None
        return model_settings.base_url, model_settings.api_key.get_secret_value()

    def _resolve_chat_indicators(self) -> tuple[IndicatorMode, list[IndicatorSpec]]:
        """解析会话工具使用的技术指标集合：跟随界面模式偏好（流派预设 vs 独立自定义指标方案）。"""
        mode, specs, warning = resolve_indicator_preferences(
            self.ui_preference_service.get("analysis_indicator_mode"),
            self.ui_preference_service.get("analysis_indicator_preset"),
            self.ui_preference_service.get("analysis_custom_indicators"),
        )
        if warning is not None:
            self.log_service.warning("gateway.ui_preferences", warning)
        return mode, specs

    def chat_available_models(self) -> list[str]:
        settings_service = self.settings_service
        if settings_service is None:
            from prophex_gateway.services.infra.provider_catalog import fallback_models

            return fallback_models()
        return settings_service.available_models()

    def chat_default_model(self) -> str:
        settings_service = self.settings_service
        if settings_service is None:
            from prophex_gateway.models.model_ids import normalize_model_id
            from prophex_gateway.services.infra.provider_catalog import fallback_models

            return normalize_model_id(fallback_models()[0])
        return settings_service.get_internal().chat_model.model

    def shutdown(self) -> None:
        if self._is_shut_down:
            return
        self._is_shut_down = True
        self.log_service.info("gateway.runtime", "Runtime shutting down")
        # 1. 先发出全部后台服务与线程的停止/取消信号并唤醒 SSE 订阅队列。
        if self.readiness_service is not None:
            self.readiness_service.shutdown()
        self.chat_turn_registry.cancel_all()
        self.chat_event_broker.close_all()
        self.research.request_shutdown()
        self.market_stream_service.stop()
        self.alert_service.shutdown()
        # 2. 立即关闭上游 HTTP 连接池，使阻塞在网络读上的分析/会话工作线程快速中断返回。
        if self.binance_client is not None:
            self.binance_client.shutdown()
        self.binance_vision_archive.shutdown()
        self.provider_registry_service.shutdown()
        self.chat_provider_client.close()
        self.chat_web_client.close()
        # 3. 回收任务、下载、多角色执行池、研究后台线程、行情刷新与会话线程。
        self.task_service.shutdown()
        self.market_download_service.shutdown()
        self.derivatives_warmup_service.shutdown()
        self.persona_runner_service.shutdown()
        self.research.join_workers(timeout=2.0)
        self.market_service.shutdown()
        self.chat_turn_registry.join_all(timeout=2.0)
        # 4. 全部业务线程退出后再关闭 SQLite 存储与运行锁。
        for thread in self._background_threads:
            if thread.is_alive():
                thread.join(timeout=2)
                if thread.is_alive():
                    self.log_service.warning(
                        "gateway.runtime",
                        f"Background thread {thread.name} did not exit within timeout",
                    )
        self.research.close_store()
        self.storage.close()
        self._remove_discovery_record()
        self._background_threads.clear()
        if self._gateway_lock is not None:
            release_gateway_lock(self._gateway_lock)
            self._gateway_lock = None
        self.log_service.close()

    def _start_background_thread(self, target: Callable[[], None]) -> None:
        thread = Thread(target=target, daemon=True)
        self._background_threads.append(thread)
        thread.start()

    def _default_runtime_mode(self) -> str:
        if self.readiness_service is not None:
            return self.readiness_service.runtime_mode
        self.log_service.warning(
            "gateway.runtime", "readiness_service not initialized, falling back to 'unknown'"
        )
        return "unknown"

    def _write_discovery_record(self) -> None:
        if self.discovery is None:
            return
        path = self.settings.paths.discovery_file
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(
            self.discovery.model_dump(mode="json", exclude={"token"}), ensure_ascii=True, indent=2
        )
        fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp_path, path)
        except OSError:
            try:
                os.unlink(tmp_path)
            except OSError:
                logger.debug("Failed to clean up tmp file: %s", tmp_path)
            raise

    def _remove_discovery_record(self) -> None:
        try:
            self.settings.paths.discovery_file.unlink(missing_ok=True)
        except OSError:
            self.log_service.warning(
                "gateway.runtime", "Failed to remove discovery file during shutdown"
            )

    def _read_closed_candles_since(
        self, symbol: str, timeframe: str, since: datetime
    ) -> list[ClosedCandleSample]:
        interval_ms = TIMEFRAME_MS.get(timeframe)
        if interval_ms is None:
            return []
        last_closed = last_closed_epoch(self.market_data_store.now(), timeframe)
        since_ms = int(since.timestamp() * 1000)
        start_ms = max(0, since_ms - interval_ms + 1)
        if last_closed < 0 or start_ms > last_closed:
            return []
        if (
            self.market_service.current_live_source() == "live"
            and current_thread().name != "prophex-market-stream"
        ):
            try:
                self.market_data_store.ensure_range(
                    symbol, timeframe, start_ms, last_closed, max_pages=1
                )
            except (OSError, RuntimeError, ValueError):
                self.log_service.debug(
                    "gateway.alerts", f"Offline candle gap fill skipped for {symbol} {timeframe}"
                )
        try:
            rows = self.market_data_store.read_range_local(
                symbol, timeframe, start_ms, last_closed, limit=500
            )
        except (OSError, ValueError):
            return []
        return parse_closed_candle_samples(
            rows, interval_ms=interval_ms, since_ms=since_ms, last_closed=last_closed
        )

    def _run_background_full_probe(self) -> None:
        try:
            if self.readiness_service is None:
                self.log_service.warning(
                    "gateway.runtime",
                    "Background full probe skipped: readiness_service not initialized",
                )
                return
            self.readiness_service.refresh(full_probe=True)
            self.alert_service.evaluate_startup_gaps()
        except (OSError, RuntimeError) as exc:
            self.log_service.error(
                "gateway.runtime", f"Background full readiness probe failed: {exc}"
            )
