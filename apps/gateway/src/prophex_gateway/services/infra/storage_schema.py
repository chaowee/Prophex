"""SQLite schema migrations for the gateway storage backend.

v1–v15 的历史迁移住在 [storage_schema_history.py](storage_schema_history.py)（v22 加入后
本文件超 750 行预算、按 check-maintainability 的处置拆出）；本文件保留 `_run_script`、
v16 起的迁移、注册表与 runner。迁移史是**只追加**的：历史函数体不再改写，新迁移写在
本文件并追加注册表。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.services.infra.alert_migrations import _apply_price_alerts_schema
from prophex_gateway.services.infra.legacy_payload_migrations import (
    _apply_normalize_legacy_payloads,
)
from prophex_gateway.services.infra.log_service import LogService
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
from prophex_gateway.services.infra.storage_reports import project_report_row_columns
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


# v1–v15 的历史迁移住在 storage_schema_history.py（v22 超预算后拆出）；
# 下面这些名字是测试与注册表的既有访问面，经 re-export 保持不变。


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
    """v19：识别域整体移除；识别资产与决定直接删除，旧手画资产的 origin/state 由读路径忽略。"""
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


def _apply_report_inputs_schema(connection: sqlite3.Connection) -> None:
    """报告输入快照，一份报告一行；随报告删除，不自动保留。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS report_inputs (
            report_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES reports(report_id)
        );
        CREATE INDEX IF NOT EXISTS idx_report_inputs_symbol
            ON report_inputs(symbol, updated_at DESC);
        """,
    )


def _apply_chat_event_format_version(connection: sqlite3.Connection) -> None:
    """v23：事件日志格式版本。已有行按 v1 认（它们就是 v1 写下的）。

    门在**读侧**：高于当前支持版本的行让投影失败关闭，不能把未来 payload 当空事件跳过。
    """
    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chat_events)")}
    if "format_version" not in columns:
        connection.execute(
            "ALTER TABLE chat_events ADD COLUMN format_version INTEGER NOT NULL DEFAULT 1"
        )


def _apply_chat_events_ignorable(connection: sqlite3.Connection) -> None:
    """v25：未知事件类型的可跳过标记。

    默认 0 = required：读到不认识的 type 就必须失败关闭；写入方显式标 1 才能让
    旧读侧跳过它。当前没有事件使用 1；这是给未来 log-only 类型的逃生口。
    """
    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chat_events)")}
    if "ignorable" not in columns:
        connection.execute(
            "ALTER TABLE chat_events ADD COLUMN ignorable INTEGER NOT NULL DEFAULT 0"
        )


def _apply_chat_attachments_schema(connection: sqlite3.Connection) -> None:
    """v26：Chat 图片附件元数据表（文件按 sha256 存磁盘）。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chat_attachments (
            attachment_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            mime TEXT NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            bytes INTEGER NOT NULL,
            name TEXT NOT NULL,
            message_id TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (session_id, sha256),
            FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_chat_attachments_session
            ON chat_attachments(session_id);
        CREATE INDEX IF NOT EXISTS idx_chat_attachments_sha
            ON chat_attachments(sha256);
        """,
    )


def _apply_chat_untitled_titles(connection: sqlite3.Connection) -> None:
    """v32：未命名会话标题归一为空串哨兵。"""
    connection.execute("UPDATE chat_sessions SET title = '' WHERE title IN ('新会话', '图片')")


def _apply_chat_sessions_schema(connection: sqlite3.Connection) -> None:
    """v22：Chat 会话与追加事件日志。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chat_sessions (
            session_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            model TEXT,
            web_enabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_events (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            event_id TEXT NOT NULL,
            type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id)
        );
        """,
    )


def _apply_drop_history_entries_schema(connection: sqlite3.Connection) -> None:
    """`history_entries` 已无任何写入方与读取方（报告内容全进 `reports.payload_json`）。

    表是空壳加三个死索引，留着只会让 schema 谎报还有一个在用的"历史条目"概念。有意保留的
    历史形状：全新库仍会在 v1 建出这张表、到 v24 再删掉——迁移史是**只追加**的，v1/v9 不能
    被改写（否则全新库与已升过级的库会有两条不同的迁移轨迹）。v9 归档出的
    `history_entries_v3_archived` 是用户历史数据，这里不动。
    """
    _run_script(
        connection,
        """
        DROP TABLE IF EXISTS history_entries;
        """,
    )


def _apply_ui_preferences_schema(connection: sqlite3.Connection) -> None:
    """v28：界面偏好独立成表。

    业务库已经是本机唯一的持久化来源；图表指标、图层显隐、右侧留白、聊天页签、
    工作台视图这些浏览器视图偏好也跟随它走，备份只需复制状态目录。payload 的形状
    由前端持有，服务端只按 key 存取，避免把同一份 schema 抄成两处。
    """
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


def _apply_report_summary_projection_and_indexes(connection: sqlite3.Connection) -> None:
    """v33：报告列表摘要投影列、接力引用索引与运行期任务更新时间索引。"""
    existing_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(reports)").fetchall()
    }
    if "summary_json" not in existing_columns:
        connection.execute("ALTER TABLE reports ADD COLUMN summary_json TEXT")
    if "reference_report_id" not in existing_columns:
        connection.execute("ALTER TABLE reports ADD COLUMN reference_report_id TEXT")

    rows = connection.execute("SELECT report_id, payload_json FROM reports").fetchall()
    if rows:
        updates = [
            (*project_report_row_columns(str(row["payload_json"])), str(row["report_id"]))
            for row in rows
        ]
        connection.executemany(
            "UPDATE reports SET summary_json = ?, reference_report_id = ? WHERE report_id = ?",
            updates,
        )

    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_updated_at ON reports(updated_at DESC, report_id DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_symbol_updated_at ON reports(symbol, updated_at DESC, report_id DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_reference_id ON reports(reference_report_id) WHERE reference_report_id IS NOT NULL"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_runtime_tasks_updated_at ON runtime_tasks(updated_at DESC)"
    )
    _install_reports_payload_sync_trigger(connection)


def _install_reports_payload_sync_trigger(connection: sqlite3.Connection) -> None:
    """确保直接修改 `reports.payload_json` 时同步重算 `reference_report_id` 与 `summary_json`。"""
    connection.execute("DROP TRIGGER IF EXISTS trg_reports_payload_sync")
    connection.execute(
        """
        CREATE TRIGGER trg_reports_payload_sync
        AFTER UPDATE OF payload_json ON reports
        WHEN NEW.summary_json IS OLD.summary_json
        BEGIN
            UPDATE reports
            SET reference_report_id = CASE
                    WHEN json_valid(NEW.payload_json) THEN COALESCE(
                        json_extract(NEW.payload_json, '$.report.reference.report_id'),
                        json_extract(NEW.payload_json, '$.reference.report_id')
                    )
                    ELSE NULL
                END,
                summary_json = (
                    SELECT CASE
                        WHEN doc IS NOT NULL
                         AND json_type(doc) = 'object'
                         AND json_extract(doc, '$.report_id') IS NOT NULL
                         AND json_extract(doc, '$.task_id') IS NOT NULL
                         AND json_extract(doc, '$.symbol') IS NOT NULL
                         AND json_extract(doc, '$.status') IN ('completed', 'partial', 'cancelled')
                        THEN json_object(
                            'report_id', json_extract(doc, '$.report_id'),
                            'task_id', json_extract(doc, '$.task_id'),
                            'symbol', json_extract(doc, '$.symbol'),
                            'output_language', CASE
                                WHEN json_extract(doc, '$.output_language') IN ('zh-CN', 'en-US')
                                THEN json_extract(doc, '$.output_language')
                                ELSE 'zh-CN'
                            END,
                            'status', json_extract(doc, '$.status'),
                            'created_at', COALESCE(json_extract(doc, '$.created_at'), NEW.created_at),
                            'updated_at', COALESCE(json_extract(doc, '$.updated_at'), NEW.updated_at),
                            'summary', CASE
                                WHEN json_type(doc, '$.summary') = 'object'
                                THEN json(json_extract(doc, '$.summary'))
                                ELSE NULL
                            END,
                            'data_quality', CASE
                                WHEN json_type(doc, '$.data_quality') = 'object'
                                THEN json(json_extract(doc, '$.data_quality'))
                                ELSE NULL
                            END,
                            'reference_report_id', json_extract(doc, '$.reference.report_id'),
                            'ruling_state', CASE
                                WHEN json_extract(doc, '$.execution_plans.ruling_state') IN ('actionable_selected', 'resting_watch', 'standby')
                                THEN json_extract(doc, '$.execution_plans.ruling_state')
                                ELSE 'standby'
                            END
                        )
                        ELSE NULL
                    END
                    FROM (
                        SELECT CASE
                            WHEN NOT json_valid(NEW.payload_json) THEN NULL
                            WHEN json_type(NEW.payload_json, '$.report') = 'object'
                            THEN json_extract(NEW.payload_json, '$.report')
                            ELSE NEW.payload_json
                        END AS doc
                    )
                )
            WHERE report_id = NEW.report_id;
        END
        """
    )


def _apply_refresh_reports_payload_sync_trigger(connection: sqlite3.Connection) -> None:
    """v34：刷新 `trg_reports_payload_sync`，使直接更新 `payload_json` 时重算 `summary_json`。"""
    rows = connection.execute("SELECT report_id, payload_json FROM reports").fetchall()
    if rows:
        updates = [
            (*project_report_row_columns(str(row["payload_json"])), str(row["report_id"]))
            for row in rows
        ]
        connection.executemany(
            "UPDATE reports SET summary_json = ?, reference_report_id = ? WHERE report_id = ?",
            updates,
        )
    _install_reports_payload_sync_trigger(connection)


# --- Migration registry (moved from storage.py) ---
# 迁移注册表与它的迁移、MigrationRecord、runner 同住一处；settings 域的退役清库三迁移
# 住在 `services/settings/retire_migrations.py`（退役键是 settings 的事实）。
# SQLiteStorage._MIGRATIONS 只是引用它（测试经类属性访问，契约不变）。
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
)

# --- Migration runner + pre-migration backup (moved from storage.py) ---

BACKUP_KEEP = 3
BACKUP_SUFFIX = ".bak-v"


def backup_paths(
    database_file: Path, *, keep: int = BACKUP_KEEP, suffix: str = BACKUP_SUFFIX
) -> list[Path]:
    return [database_file.with_name(f"{database_file.name}{suffix}{i}") for i in range(1, keep + 1)]


def verify_integrity(conn: sqlite3.Connection, database_file: Path) -> None:
    """迁移前做 PRAGMA quick_check，失败立即抛错并附恢复指引，不静默继续。"""
    row = conn.execute("PRAGMA quick_check").fetchone()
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
        (schema_name, version, utc_now_iso(), status),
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
        # Python 3.12 sqlite3 legacy 事务模式下 `with conn:` 不包裹 DDL
        # （CREATE TABLE 等会隐式提交），迁移失败将无法回滚。
        # 显式 BEGIN IMMEDIATE 保证整个迁移原子性。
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
