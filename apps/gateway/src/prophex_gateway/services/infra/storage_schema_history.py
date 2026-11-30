"""storage schema 的**历史迁移**（v1–v15）：只被 `storage_schema.GATEWAY_MIGRATIONS` 引用。

从 storage_schema.py 拆出（v22 加入后原文件超 750 行预算，check-maintainability 的
处置是拆分而非抬预算）。这些函数**只追加、不改写**——迁移史是只读的，函数体不再变；
新的迁移写在 storage_schema.py 里，不要加到这里。`_run_script` 也在本文件
（历史迁移与 v16+ 的新迁移都用它，由 storage_schema 从这里导入）。
"""

from __future__ import annotations

import sqlite3


def _run_script(connection: sqlite3.Connection, script: str) -> None:
    """在一个**已有事务**里逐条执行多语句 DDL。

    `executescript` 会在执行前提交挂起事务（CPython 的既有行为），于是
    `run_migrations` 外面那个 `BEGIN IMMEDIATE` 在第一条 DDL 之前就没了——
    中途失败时 `rollback` 什么也回不去。这里用 `sqlite3.complete_statement`
    切分后逐条 `execute`，DDL 与 `record_migration` 留在同一个事务里。
    """
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if not sqlite3.complete_statement(pending):
            continue
        statement = pending.strip()
        if statement and not statement.startswith("--"):
            connection.execute(statement)
        pending = ""
    remainder = pending.strip()
    if remainder and not remainder.startswith("--"):
        connection.execute(remainder)


def _apply_initial_schema(connection: sqlite3.Connection) -> None:
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS reports (
            report_id TEXT PRIMARY KEY,
            task_id TEXT,
            symbol TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('completed', 'partial', 'cancelled')),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS history_entries (
            entry_id TEXT PRIMARY KEY,
            report_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            direction TEXT,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES reports(report_id)
        );

        CREATE TABLE IF NOT EXISTS settings (
            settings_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_history_created_at ON history_entries(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_history_report_id ON history_entries(report_id);
        CREATE INDEX IF NOT EXISTS idx_history_symbol ON history_entries(symbol);

        CREATE INDEX IF NOT EXISTS idx_reports_symbol_updated_at ON reports(symbol, updated_at DESC);
        """,
    )


def _apply_watchlist_schema(connection: sqlite3.Connection) -> None:
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS watchlist_symbols (
            symbol TEXT PRIMARY KEY,
            sort_order INTEGER NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    )


def _apply_task_persistence_schema(connection: sqlite3.Connection) -> None:
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS runtime_tasks (
            task_id TEXT PRIMARY KEY,
            request_json TEXT NOT NULL,
            task_json TEXT NOT NULL,
            session_json TEXT NOT NULL,
            queue_order INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS runtime_task_events (
            task_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (task_id, seq)
        );
        CREATE INDEX IF NOT EXISTS idx_runtime_tasks_queue ON runtime_tasks(queue_order, updated_at);
        """,
    )


def _apply_chart_objects_schema(connection: sqlite3.Connection) -> None:
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chart_objects (
            object_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chart_objects_symbol_updated_at
            ON chart_objects(symbol, updated_at ASC);
        """,
    )


def _apply_chart_workspace_schema(connection: sqlite3.Connection) -> None:
    # v6 may have been interrupted after one or more ALTER TABLE statements.
    # SQLite does not support ADD COLUMN IF NOT EXISTS on every supported
    # runtime, so inspect the table and add only missing columns before the
    # idempotent index/table definitions below.
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(chart_objects)").fetchall()
    }
    for column, declaration in (
        ("group_id", "TEXT"),
        ("visibility_start_at", "TEXT"),
        ("visibility_end_at", "TEXT"),
    ):
        if column not in columns:
            connection.execute(f"ALTER TABLE chart_objects ADD COLUMN {column} {declaration}")
    _run_script(
        connection,
        """
        CREATE INDEX IF NOT EXISTS idx_chart_objects_group_id ON chart_objects(group_id);

        CREATE TABLE IF NOT EXISTS chart_object_groups (
            group_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            name TEXT NOT NULL,
            note TEXT,
            is_visible INTEGER NOT NULL DEFAULT 1,
            is_locked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chart_object_groups_symbol_updated_at
            ON chart_object_groups(symbol, updated_at ASC);

        CREATE TABLE IF NOT EXISTS chart_tool_preferences (
            tool TEXT PRIMARY KEY,
            style_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    )


def _apply_report_chart_suggestions_schema(connection: sqlite3.Connection) -> None:
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS report_chart_suggestions (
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
        CREATE INDEX IF NOT EXISTS idx_report_chart_suggestions_symbol
            ON report_chart_suggestions(symbol, updated_at DESC);

        CREATE TABLE IF NOT EXISTS report_chart_suggestion_actions (
            report_id TEXT NOT NULL,
            suggestion_key TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('accepted', 'ignored', 'converted')),
            object_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (report_id, suggestion_key),
            FOREIGN KEY (report_id, suggestion_key)
                REFERENCES report_chart_suggestions(report_id, suggestion_key)
        );
        CREATE INDEX IF NOT EXISTS idx_report_chart_suggestion_actions_object
            ON report_chart_suggestion_actions(object_id);
        """,
    )


def _reset_runtime_projection_schema(connection: sqlite3.Connection) -> None:
    # 原实现为破坏性 DELETE FROM，无备份无确认，升级即丢历史报告。
    # 改为 RENAME TO *_bak_v3 保留旧数据备份，再调用 _apply_initial_schema 重建空表。
    # 若备份表已存在（重复迁移），先 DROP 旧备份避免 ALTER TABLE RENAME 失败。
    # event_summaries 为死 schema（无业务代码引用），直接 DROP 不再备份。
    _run_script(
        connection,
        """
        DROP TABLE IF EXISTS history_entries_bak_v3;
        DROP TABLE IF EXISTS reports_bak_v3;
        DROP TABLE IF EXISTS event_summaries_bak_v3;

        ALTER TABLE history_entries RENAME TO history_entries_bak_v3;
        ALTER TABLE reports RENAME TO reports_bak_v3;
        DROP TABLE IF EXISTS event_summaries;
        """,
    )
    # 重建空表（_apply_initial_schema 全部使用 CREATE TABLE IF NOT EXISTS，可安全重入）
    _apply_initial_schema(connection)


def _apply_remove_chart_object_groups_schema(connection: sqlite3.Connection) -> None:
    # 产品决策：移除“交易计划”图层分组概念。分组表及其索引随表删除；
    # chart_objects.group_id 需要先删索引再删列（SQLite DROP COLUMN 要求列未被索引引用）。
    _run_script(
        connection,
        """
        DROP INDEX IF EXISTS idx_chart_objects_group_id;
        DROP TABLE IF EXISTS chart_object_groups;
        """,
    )
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(chart_objects)").fetchall()
    }
    if "group_id" in columns:
        connection.execute("ALTER TABLE chart_objects DROP COLUMN group_id")


def _apply_restore_v3_backups(connection: sqlite3.Connection) -> None:
    """回迁 v3 迁移滞留的历史报告数据。

    v3 曾将 reports/history_entries 重命名为 *_bak_v3 并重建空表，造成
    历史报告滞留备份表。本迁移保守回迁：
    - 只回迁 status IN ('completed','partial') 的报告（cancelled 无业务价值）；
    - 仅回迁 report_id 不冲突的行（INSERT OR IGNORE，避免覆盖现有数据）；
    - 回迁完成后将 bak 表改名为 *_v3_archived，保留现场并避免重复处理。
    """

    def table_exists(name: str) -> bool:
        return (
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
            ).fetchone()
            is not None
        )

    if table_exists("reports_bak_v3"):
        connection.execute(
            """
            INSERT OR IGNORE INTO reports (report_id, task_id, symbol, status, payload_json, created_at, updated_at)
            SELECT report_id, task_id, symbol, status, payload_json, created_at, updated_at
            FROM reports_bak_v3
            WHERE status IN ('completed', 'partial')
            """
        )
        connection.execute("ALTER TABLE reports_bak_v3 RENAME TO reports_v3_archived")
    if table_exists("history_entries_bak_v3"):
        connection.execute(
            """
            INSERT OR IGNORE INTO history_entries (entry_id, report_id, symbol, direction, summary, created_at)
            SELECT entry_id, report_id, symbol, direction, summary, created_at
            FROM history_entries_bak_v3
            WHERE report_id IN (SELECT report_id FROM reports)
            """
        )
        connection.execute(
            "ALTER TABLE history_entries_bak_v3 RENAME TO history_entries_v3_archived"
        )


def _apply_market_candles_schema(connection: sqlite3.Connection) -> None:
    """v10：Binance K 线本地缓存表。

    ts 存 epoch-ms（Binance kline 开盘时间），与 BinanceClient.get_klines
    返回的字段同构；扩展列（quote_volume 等）可空，兼容仅 6 字段的实时流数据。
    """
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS market_candles (
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            ts INTEGER NOT NULL,
            open TEXT NOT NULL,
            high TEXT NOT NULL,
            low TEXT NOT NULL,
            close TEXT NOT NULL,
            volume TEXT NOT NULL,
            quote_volume TEXT,
            trade_count INTEGER,
            taker_buy_base_volume TEXT,
            taker_buy_quote_volume TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (symbol, timeframe, ts)
        );
        CREATE INDEX IF NOT EXISTS idx_market_candles_lookup
            ON market_candles(symbol, timeframe, ts DESC);
        """,
    )


def _apply_chart_object_version_schema(connection: sqlite3.Connection) -> None:
    """v11：chart_objects 乐观并发版本列 + 与 list_rows 排序匹配的索引。

    version 供 PATCH 做 WHERE object_id = ? AND version = ? 的冲突检测；
    旧数据默认为 1。索引 (symbol, created_at) 与 list_rows 的
    ORDER BY created_at ASC 对齐（原 (symbol, updated_at) 索引不匹配）。
    """
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(chart_objects)").fetchall()
    }
    if "version" not in columns:
        connection.execute(
            "ALTER TABLE chart_objects ADD COLUMN version INTEGER NOT NULL DEFAULT 1"
        )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_chart_objects_symbol_created_at "
        "ON chart_objects(symbol, created_at ASC)"
    )


def _apply_chart_object_origin_report_index(connection: sqlite3.Connection) -> None:
    """v12：chart_objects.origin_report_id 表达式索引。

    与 _report_is_referenced 的 json_extract(payload_json, '$.origin_report_id') = ?
    精确匹配对齐，避免删除报告前的引用检查退化为全表扫描。
    加 WHERE json_valid(payload_json) 守卫：表达式索引会在写入时求值，
    无守卫则畸形 payload_json 的 INSERT 会直接抛 malformed JSON，
    破坏「畸形历史行可跳过」的韧性契约。
    """
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_chart_objects_origin_report_id "
        "ON chart_objects(json_extract(payload_json, '$.origin_report_id')) "
        "WHERE json_valid(payload_json)"
    )


def _apply_drop_market_candles_schema(connection: sqlite3.Connection) -> None:
    # 产品决策：行情 K 线不再放在业务库里。market_candles 只是一份**可再生的缓存**
    # （K 线随时能重新取回），而行情现在落在按交易对分文件的行情库
    # （services/market_store）里——这张表已经没有读者，留着只会让同一件事有两个存放处。
    # 有意保留的历史形状：全新库仍会在 v10 建出这张表、到 v13 再删掉。迁移史是**只追加**
    # 的，v10 不能被改写（否则全新库与已升到 v10+ 的库会有两条不同的迁移轨迹）。
    _run_script(
        connection,
        """
        DROP TABLE IF EXISTS market_candles;
        """,
    )


def _apply_rule_candidate_decisions_schema(connection: sqlite3.Connection) -> None:
    """规则候选的人工决定：保留 / 忽略（没有这一行 = pending）。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS rule_candidate_decisions (
            symbol TEXT NOT NULL,
            candidate_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('accepted', 'ignored')),
            object_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (symbol, candidate_id)
        );
        CREATE INDEX IF NOT EXISTS idx_rule_candidate_decisions_object
            ON rule_candidate_decisions(object_id);
        """,
    )


def _reset_rule_candidate_decisions_schema(connection: sqlite3.Connection) -> None:
    """清空 `rule_candidate_decisions`：历史 id 的材料不含周期，全部作废。"""
    connection.execute("DELETE FROM rule_candidate_decisions")
