"""业务库门面：组合连接引擎与按域拆分的 SQLite 仓储。

`SQLiteStorage` 自身只保留连接生命周期入口，并把设置、报告、自选、运行期任务、
任务事件与 Chat 等域方法显式委托给同包仓储，同时满足 `services/infra/protocols.py`
里按域拆分的全部存储协议。
"""

from __future__ import annotations

import sqlite3
from contextlib import AbstractContextManager
from pathlib import Path

from prophex_gateway.models.system import MigrationState
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage_chat_repository import ChatRepository
from prophex_gateway.services.infra.storage_engine import StorageEngine
from prophex_gateway.services.infra.storage_report_repository import ReportRepository
from prophex_gateway.services.infra.storage_runtime_repository import (
    RuntimeTaskRepository,
    TaskEventRepository,
)
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS
from prophex_gateway.services.infra.storage_settings_repository import SettingsRepository
from prophex_gateway.services.infra.storage_watchlist_repository import WatchlistRepository

__all__ = ["SQLiteStorage"]


class SQLiteStorage:
    _SCHEMA_NAME = "gateway"
    # 迁移注册表本体在 storage_schema.py；保留类属性以维持 `SQLiteStorage._MIGRATIONS` 的既有访问契约
    # （测试会替换注册表来验证旧版本升级路径）。
    _MIGRATIONS = GATEWAY_MIGRATIONS

    def __init__(
        self,
        database_file: Path | str,
        log_service: LogService | None = None,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._engine = StorageEngine(
            database_file,
            schema_name=self._SCHEMA_NAME,
            log_service=log_service,
        )
        self._settings = SettingsRepository(self._engine, log_service, clock=clock)
        self._reports = ReportRepository(self._engine, log_service, clock=clock)
        self._watchlist = WatchlistRepository(self._engine, log_service, clock=clock)
        self._runtime_tasks = RuntimeTaskRepository(self._engine, clock=clock)
        self._task_events = TaskEventRepository(self._engine)
        self._chat = ChatRepository(self._engine, log_service)

        # 设置载荷
        self.get_settings_payload = self._settings.get_settings_payload
        self.upsert_settings_payload = self._settings.upsert_settings_payload

        # 报告与事后核验缓存
        self.upsert_report_payload = self._reports.upsert_report_payload
        self.get_report_payload = self._reports.get_report_payload
        self.get_report_with_neighbors = self._reports.get_report_with_neighbors
        self.get_report_input = self._reports.get_report_input
        self.list_report_page = self._reports.list_report_page
        self.latest_report_payload = self._reports.latest_report_payload
        self.latest_report_conclusions = self._reports.latest_report_conclusions
        self.get_report_plan_outcomes = self._reports.get_report_plan_outcomes
        self.upsert_report_plan_outcomes = self._reports.upsert_report_plan_outcomes
        self.delete_report_plan_outcomes_for_symbol = (
            self._reports.delete_report_plan_outcomes_for_symbol
        )
        self.delete_report_and_history = self._reports.delete_report_and_history
        self.is_report_referenced = self._reports.is_report_referenced

        # 自选列表
        self.list_watchlist_rows = self._watchlist.list_watchlist_rows
        self.seed_watchlist_defaults = self._watchlist.seed_watchlist_defaults
        self.upsert_watchlist_symbol = self._watchlist.upsert_watchlist_symbol
        self.delete_watchlist_symbol = self._watchlist.delete_watchlist_symbol
        self.reorder_watchlist_symbols = self._watchlist.reorder_watchlist_symbols

        # 运行期任务与事件日志
        self.upsert_runtime_task = self._runtime_tasks.upsert_runtime_task
        self.list_runtime_tasks = self._runtime_tasks.list_runtime_tasks
        self.list_recent_runtime_tasks = self._runtime_tasks.list_recent_runtime_tasks
        self.prune_expired_runtime_tasks = self._runtime_tasks.prune_expired_runtime_tasks
        self.delete_runtime_task = self._runtime_tasks.delete_runtime_task
        self.append_runtime_task_event = self._task_events.append_runtime_task_event
        self.list_runtime_task_events = self._task_events.list_runtime_task_events
        self.max_runtime_task_event_seq = self._task_events.max_runtime_task_event_seq

        # Chat 会话与事件
        self.upsert_chat_session = self._chat.upsert_chat_session
        self.get_chat_session = self._chat.get_chat_session
        self.list_chat_sessions = self._chat.list_chat_sessions
        self.count_chat_sessions = self._chat.count_chat_sessions
        self.delete_chat_session = self._chat.delete_chat_session
        self.append_chat_event = self._chat.append_chat_event
        self.list_chat_events = self._chat.list_chat_events
        self.max_chat_event_seq = self._chat.max_chat_event_seq
        self.list_chat_event_types = self._chat.list_chat_event_types
        self.get_chat_event = self._chat.get_chat_event
        self.max_chat_event_format_version = self._chat.max_chat_event_format_version
        self.list_open_turn_session_ids = self._chat.list_open_turn_session_ids
        self.find_unknown_chat_event = self._chat.find_unknown_chat_event

    def read_connection(self) -> AbstractContextManager[sqlite3.Connection]:
        return self._engine.read_connection()

    def write_connection(self) -> AbstractContextManager[sqlite3.Connection]:
        return self._engine.write_connection()

    def initialize(self) -> None:
        self._engine.initialize(self._MIGRATIONS)

    def close(self) -> None:
        self._engine.close()

    def is_connected(self) -> bool:
        """暴露公有方法，替代 health.py 直接访问 _connection 私有属性。"""
        return self._engine.is_connected()

    def get_migration_state(self) -> MigrationState:
        return self._engine.get_migration_state()

    @property
    def database_file(self) -> Path:
        return self._engine.database_file
