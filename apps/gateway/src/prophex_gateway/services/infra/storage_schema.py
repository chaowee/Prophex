"""SQLite schema 迁移注册表、迁移前备份轮转与原子执行器。

迁移按业务域分置在同包协作模块（`storage_schema_history`、`chat_migrations`、
`report_migrations`、`alert_migrations`、`retire_migrations`、`legacy_payload_migrations`）；
本文件集中维护 `GATEWAY_MIGRATIONS` 顺序注册表与只追加执行器。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from prophex_gateway.services.infra.alert_migrations import (
    _apply_price_alerts_schema,
    _apply_price_alerts_soft_delete,
)
from prophex_gateway.services.infra.chat_migrations import (
    _apply_chat_attachments_schema,
    _apply_chat_event_format_version,
    _apply_chat_events_ignorable,
    _apply_chat_sessions_schema,
    _apply_chat_untitled_titles,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK
from prophex_gateway.services.infra.legacy_payload_migrations import (
    _apply_normalize_legacy_payloads,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.report_migrations import (
    _apply_document_serial_numbers,
    _apply_performance_indexes_and_outcome_cache,
    _apply_refresh_reports_payload_sync_trigger,
    _apply_report_inputs_schema,
    _apply_report_summary_projection_and_indexes,
)
from prophex_gateway.services.infra.research_migrations import (
    _apply_research_and_decision_schema,
)
from prophex_gateway.services.infra.retire_migrations import (
    _apply_drop_empty_v3_archives,
    _apply_retire_diagnostics_preferences,
    _apply_retire_indicator_check_setting,
    _apply_retire_judgment_profile_fields,
    _apply_retire_trading_profile_fields,
    _apply_retire_unread_settings_fields,
    _apply_retire_workflow_defaults_pipeline_fields,
    _apply_retire_workspace_live_refresh_setting,
    _apply_tactical_report_v2_schema,
)
from prophex_gateway.services.infra.storage_schema_history import (
    _apply_chart_object_origin_report_index,
    _apply_chart_object_version_schema,
    _apply_chart_objects_schema,
    _apply_chart_workspace_schema,
    _apply_drop_market_candles_schema,
    _apply_initial_schema,
    _apply_market_candles_schema,
    _apply_remove_chart_object_groups_schema,
    _apply_report_chart_suggestions_schema,
    _apply_restore_v3_backups,
    _apply_rule_candidate_decisions_schema,
    _apply_task_persistence_schema,
    _apply_watchlist_schema,
    _reset_rule_candidate_decisions_schema,
    _reset_runtime_projection_schema,
    _run_script,
)


@dataclass(frozen=True)
class MigrationRecord:
    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]


def _apply_chart_asset_schema(connection: sqlite3.Connection) -> None:
    """v16：单一 ChartAsset + proposal 评审表。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chart_assets (
            asset_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            visibility_start_at TEXT,
            visibility_end_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            version INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_chart_assets_symbol_created_at
            ON chart_assets(symbol, created_at ASC);
        CREATE INDEX IF NOT EXISTS idx_chart_assets_candidate
            ON chart_assets(json_extract(payload_json, '$.origin.candidate_id'))
            WHERE json_valid(payload_json);

        CREATE TABLE IF NOT EXISTS recognition_decisions (
            symbol TEXT NOT NULL,
            candidate_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'ignored')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (symbol, candidate_id)
        );

        CREATE TABLE IF NOT EXISTS report_suggestions (
            report_id TEXT NOT NULL,
            suggestion_key TEXT NOT NULL,
            symbol TEXT NOT NULL,
            report_version TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (report_id, suggestion_key),
            FOREIGN KEY (report_id) REFERENCES reports(report_id)
        );
        CREATE INDEX IF NOT EXISTS idx_report_suggestions_symbol
            ON report_suggestions(symbol, updated_at DESC);

        CREATE TABLE IF NOT EXISTS report_suggestion_reviews (
            report_id TEXT NOT NULL,
            suggestion_key TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'ignored')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (report_id, suggestion_key),
            FOREIGN KEY (report_id, suggestion_key)
                REFERENCES report_suggestions(report_id, suggestion_key)
        );

        INSERT OR IGNORE INTO recognition_decisions(symbol, candidate_id, status, created_at, updated_at)
            SELECT symbol, candidate_id, status, created_at, updated_at
            FROM rule_candidate_decisions WHERE status = 'ignored';

        INSERT OR IGNORE INTO report_suggestions(report_id, suggestion_key, symbol, report_version, payload_json, created_at, updated_at)
            SELECT report_id, suggestion_key, symbol, report_version, payload_json, created_at, updated_at
            FROM report_chart_suggestions;

        INSERT OR IGNORE INTO report_suggestion_reviews(report_id, suggestion_key, status, created_at, updated_at)
            SELECT report_id, suggestion_key, status, created_at, updated_at
            FROM report_chart_suggestion_actions WHERE status = 'ignored';

        DROP TABLE IF EXISTS chart_objects;
        DROP TABLE IF EXISTS report_chart_suggestion_actions;
        DROP TABLE IF EXISTS report_chart_suggestions;
        DROP TABLE IF EXISTS rule_candidate_decisions;
        """,
    )


def _apply_remove_recognition_domain(connection: sqlite3.Connection) -> None:
    """v19：识别决策旧表移除，旧手画资产的 origin/state 由读路径忽略。"""
    _run_script(
        connection,
        """
        DELETE FROM chart_assets
        WHERE json_valid(payload_json)
          AND json_extract(payload_json, '$.origin.type') = 'recognition';
        DROP INDEX IF EXISTS idx_chart_assets_candidate;
        DROP TABLE IF EXISTS recognition_decisions;
        """,
    )


def _apply_drop_history_entries_schema(connection: sqlite3.Connection) -> None:
    """v24：移除无读写方的空壳 `history_entries` 表。"""
    _run_script(
        connection,
        """
        DROP TABLE IF EXISTS history_entries;
        """,
    )


def _apply_ui_preferences_schema(connection: sqlite3.Connection) -> None:
    """v28：界面偏好独立成表，随本机业务库统一持久化与备份。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS ui_preferences (
            preference_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    )


GATEWAY_MIGRATIONS = (
    MigrationRecord(version=1, name="initial_schema", apply=_apply_initial_schema),
    MigrationRecord(version=2, name="watchlist_schema", apply=_apply_watchlist_schema),
    MigrationRecord(
        version=3,
        name="reset_runtime_projection_schema",
        apply=_reset_runtime_projection_schema,
    ),
    MigrationRecord(
        version=4, name="task_persistence_schema", apply=_apply_task_persistence_schema
    ),
    MigrationRecord(version=5, name="chart_objects_schema", apply=_apply_chart_objects_schema),
    MigrationRecord(version=6, name="chart_workspace_schema", apply=_apply_chart_workspace_schema),
    MigrationRecord(
        version=7,
        name="report_chart_suggestions_schema",
        apply=_apply_report_chart_suggestions_schema,
    ),
    MigrationRecord(
        version=8,
        name="remove_chart_object_groups_schema",
        apply=_apply_remove_chart_object_groups_schema,
    ),
    MigrationRecord(version=9, name="restore_v3_backups", apply=_apply_restore_v3_backups),
    MigrationRecord(version=10, name="market_candles_schema", apply=_apply_market_candles_schema),
    MigrationRecord(
        version=11, name="chart_object_version_schema", apply=_apply_chart_object_version_schema
    ),
    MigrationRecord(
        version=12,
        name="chart_object_origin_report_index",
        apply=_apply_chart_object_origin_report_index,
    ),
    MigrationRecord(
        version=13, name="drop_market_candles", apply=_apply_drop_market_candles_schema
    ),
    MigrationRecord(
        version=14,
        name="rule_candidate_decisions_schema",
        apply=_apply_rule_candidate_decisions_schema,
    ),
    MigrationRecord(
        version=15,
        name="reset_rule_candidate_decisions",
        apply=_reset_rule_candidate_decisions_schema,
    ),
    MigrationRecord(version=16, name="chart_asset_schema", apply=_apply_chart_asset_schema),
    MigrationRecord(
        version=17,
        name="retire_trading_profile_fields",
        apply=_apply_retire_trading_profile_fields,
    ),
    MigrationRecord(
        version=18,
        name="retire_judgment_profile_fields",
        apply=_apply_retire_judgment_profile_fields,
    ),
    MigrationRecord(
        version=19,
        name="remove_recognition_domain",
        apply=_apply_remove_recognition_domain,
    ),
    MigrationRecord(
        version=20,
        name="retire_unread_settings_fields",
        apply=_apply_retire_unread_settings_fields,
    ),
    MigrationRecord(
        version=21,
        name="report_inputs_schema",
        apply=_apply_report_inputs_schema,
    ),
    MigrationRecord(
        version=22,
        name="chat_sessions_schema",
        apply=_apply_chat_sessions_schema,
    ),
    MigrationRecord(
        version=23,
        name="chat_event_format_version",
        apply=_apply_chat_event_format_version,
    ),
    MigrationRecord(
        version=24,
        name="drop_history_entries",
        apply=_apply_drop_history_entries_schema,
    ),
    MigrationRecord(
        version=25,
        name="chat_events_ignorable",
        apply=_apply_chat_events_ignorable,
    ),
    MigrationRecord(
        version=26,
        name="chat_attachments_schema",
        apply=_apply_chat_attachments_schema,
    ),
    MigrationRecord(
        version=27,
        name="retire_indicator_check_setting",
        apply=_apply_retire_indicator_check_setting,
    ),
    MigrationRecord(
        version=28,
        name="ui_preferences_schema",
        apply=_apply_ui_preferences_schema,
    ),
    MigrationRecord(
        version=29,
        name="retire_diagnostics_preferences",
        apply=_apply_retire_diagnostics_preferences,
    ),
    MigrationRecord(
        version=30,
        name="retire_workflow_defaults_pipeline_fields",
        apply=_apply_retire_workflow_defaults_pipeline_fields,
    ),
    MigrationRecord(
        version=31,
        name="retire_workspace_live_refresh_setting",
        apply=_apply_retire_workspace_live_refresh_setting,
    ),
    MigrationRecord(version=32, name="chat_untitled_titles", apply=_apply_chat_untitled_titles),
    MigrationRecord(
        version=33,
        name="report_summary_projection_and_indexes",
        apply=_apply_report_summary_projection_and_indexes,
    ),
    MigrationRecord(
        version=34,
        name="refresh_reports_payload_sync_trigger",
        apply=_apply_refresh_reports_payload_sync_trigger,
    ),
    MigrationRecord(
        version=35,
        name="drop_empty_v3_archives",
        apply=_apply_drop_empty_v3_archives,
    ),
    MigrationRecord(
        version=36,
        name="price_alerts_schema",
        apply=_apply_price_alerts_schema,
    ),
    MigrationRecord(
        version=37,
        name="tactical_report_v2_schema",
        apply=_apply_tactical_report_v2_schema,
    ),
    MigrationRecord(
        version=38,
        name="normalize_legacy_payloads",
        apply=_apply_normalize_legacy_payloads,
    ),
    MigrationRecord(
        version=39,
        name="price_alerts_soft_delete",
        apply=_apply_price_alerts_soft_delete,
    ),
    MigrationRecord(
        version=40,
        name="research_and_decision_schema",
        apply=_apply_research_and_decision_schema,
    ),
    MigrationRecord(
        version=41,
        name="document_serial_numbers",
        apply=_apply_document_serial_numbers,
    ),
    MigrationRecord(
        version=42,
        name="performance_indexes_and_outcome_cache",
        apply=_apply_performance_indexes_and_outcome_cache,
    ),
)

BACKUP_KEEP = 3
BACKUP_SUFFIX = ".bak-v"


def backup_paths(
    database_file: Path, *, keep: int = BACKUP_KEEP, suffix: str = BACKUP_SUFFIX
) -> list[Path]:
    return [database_file.with_name(f"{database_file.name}{suffix}{i}") for i in range(1, keep + 1)]


def verify_integrity(conn: sqlite3.Connection, database_file: Path) -> None:
    """迁移前做 PRAGMA quick_check(1)，失败立即抛错并附恢复指引，不静默继续。"""
    row = conn.execute("PRAGMA quick_check(1)").fetchone()
    result = "ok" if row is None else str(row[0])
    if result.lower() != "ok":
        backups = ", ".join(str(p) for p in backup_paths(database_file) if p.exists())
        hint = backups or "（无备份；如有旧备份请恢复）"
        raise RuntimeError(
            f"SQLite integrity check failed before migration (quick_check: {result}). "
            f"Restore from backup: {hint}，或删除损坏库后重新初始化（数据将丢失）。"
        )


def rotate_pre_migration_backup(
    conn: sqlite3.Connection, database_file: Path, log_service: LogService | None = None
) -> None:
    """用 VACUUM INTO 做迁移前轮转备份（保留最近 N 份）。

    先在临时文件 `.bak-tmp` 完成整库写出并校验非空，再删除最旧的 `.bak-v3` 并顺延 `.bak-v1 -> .bak-v2`、
    原子提升 `.bak-tmp -> .bak-v1`。任何一步失败都不会损毁已有的历史备份。
    """
    if not database_file.exists():
        return
    tmp_dest = database_file.with_name(f"{database_file.name}.bak-tmp")
    try:
        tmp_dest.unlink(missing_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"迁移前临时备份文件清理失败（{exc}）。请关闭占用 {tmp_dest.name} 的程序后重启网关；"
            "数据库与历史备份均未被改动。"
        ) from exc
    escaped_tmp = str(tmp_dest).replace("'", "''")
    try:
        conn.execute(f"VACUUM INTO '{escaped_tmp}'")
        if not tmp_dest.is_file() or tmp_dest.stat().st_size == 0:
            raise sqlite3.OperationalError("VACUUM INTO produced an empty backup file")
    except (sqlite3.Error, OSError):
        tmp_dest.unlink(missing_ok=True)
        raise
    dest = backup_paths(database_file)[0]
    try:
        oldest = backup_paths(database_file)[-1]
        oldest.unlink(missing_ok=True)
        for index in range(BACKUP_KEEP - 1, 0, -1):
            current = database_file.with_name(f"{database_file.name}{BACKUP_SUFFIX}{index}")
            if current.exists():
                current.replace(
                    database_file.with_name(f"{database_file.name}{BACKUP_SUFFIX}{index + 1}")
                )
        tmp_dest.replace(dest)
    except OSError as exc:
        tmp_dest.unlink(missing_ok=True)
        raise RuntimeError(
            f"迁移前备份轮转失败（{exc}）。请关闭占用 prophex.db.bak-v* 的程序后重启网关；"
            "数据库尚未被改动。"
        ) from exc
    if log_service:
        log_service.info("gateway.storage", f"Pre-migration backup created at {dest}")


def bootstrap_migration_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS migration_state (
            schema_name TEXT PRIMARY KEY,
            version INTEGER NOT NULL,
            applied_at TEXT NOT NULL,
            status TEXT NOT NULL
        )
        """,
    )
    conn.commit()


def current_version(conn: sqlite3.Connection, schema_name: str) -> int:
    row = conn.execute(
        "SELECT version FROM migration_state WHERE schema_name = ?",
        (schema_name,),
    ).fetchone()
    return 0 if row is None else int(row["version"])


def record_migration(conn: sqlite3.Connection, schema_name: str, version: int, status: str) -> None:
    conn.execute(
        """
        INSERT INTO migration_state (schema_name, version, applied_at, status)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(schema_name) DO UPDATE SET
          version = excluded.version,
          applied_at = excluded.applied_at,
          status = excluded.status
        """,
        (schema_name, version, SYSTEM_CLOCK.now_iso(), status),
    )


def run_migrations(
    conn: sqlite3.Connection,
    migrations: tuple[MigrationRecord, ...],
    schema_name: str,
    database_file: Path,
    log_service: LogService | None = None,
) -> None:
    current_ver = current_version(conn, schema_name)
    previous_version = 0
    for migration in migrations:
        assert migration.version > previous_version, (
            f"Migration versions must be strictly increasing; "
            f"got {migration.name} as v{migration.version} after v{previous_version}"
        )
        previous_version = migration.version
    latest_version = migrations[-1].version
    if current_ver > latest_version:
        available = ", ".join(str(p) for p in backup_paths(database_file) if p.exists())
        hint = available or "（无备份；如有旧备份请恢复）"
        raise RuntimeError(
            f"Database schema version is v{current_ver}, newer than this build understands "
            f"(v{latest_version}). Refusing to open it, because writing with an older schema "
            f"would corrupt it. 请用写出该数据库的程序版本打开，或恢复数据目录备份：{hint}"
        )
    for migration in migrations:
        if migration.version <= current_ver:
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            migration.apply(conn)
            record_migration(conn, schema_name, migration.version, "applied")
            conn.commit()
            if log_service:
                log_service.info(
                    "gateway.storage", f"Migration applied: v{migration.version} {migration.name}"
                )
            current_ver = migration.version
        except (sqlite3.Error, OSError) as exc:
            conn.rollback()
            backups = [p for p in backup_paths(database_file) if p.exists()]
            backup_hint = (
                f"；pre-migration backups available: {', '.join(str(p) for p in backups)}"
                if backups
                else ""
            )
            if log_service:
                log_service.error(
                    "gateway.storage",
                    f"Migration failed: v{migration.version} {migration.name}: {exc}. Rolled back{backup_hint}",
                )
            raise
    if current_ver == 0:
        with conn:
            record_migration(conn, schema_name, 0, "applied")
