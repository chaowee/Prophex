"""schema v23：Chat 会话表、追加事件日志与格式版本列。

这里只钉**存储层**的三件事：表形状随迁移就位且可重入；事件日志"只追加、seq 单调、
给不存在的会话写事件当场失败"由主键与外键守着；设置行里的 `chat_model` 段按
分段回落纪律读写。事件投影/中断收口是 `session_store` 的事，不在这里。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import SettingsUpdateRequest
from prophex_gateway.services.infra.chat_migrations import _apply_chat_untitled_titles
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS
from prophex_gateway.services.settings.settings_service import SettingsService


@pytest.fixture()
def storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    instance = SQLiteStorage(tmp_path / "prophex.db")
    instance.initialize()
    try:
        yield instance
    finally:
        instance.close()


def test_chat_tables_exist_with_the_designed_columns(storage: SQLiteStorage) -> None:
    with storage.read_connection() as conn:
        columns = {
            table: {
                str(row["name"]): str(row["type"])
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            for table in ("chat_sessions", "chat_events")
        }
    assert columns["chat_sessions"] == {
        "session_id": "TEXT",
        "title": "TEXT",
        "model": "TEXT",
        "web_enabled": "INTEGER",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }
    assert columns["chat_events"] == {
        "session_id": "TEXT",
        "seq": "INTEGER",
        "event_id": "TEXT",
        "type": "TEXT",
        "payload_json": "TEXT",
        "created_at": "TEXT",
        "format_version": "INTEGER",
        "ignorable": "INTEGER",
    }
    # 事件读路径全走 (session_id, seq) 前缀：主键唯一索引覆盖它，不得再有第二份同列索引。
    with storage.read_connection() as conn:
        indexes = [
            str(row["name"])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'chat_events'"
            ).fetchall()
        ]
    assert indexes == ["sqlite_autoindex_chat_events_1"], (
        f"chat_events 只应有主键索引，got {indexes}"
    )


def test_v22_chat_events_gain_format_version_without_losing_payload(tmp_path: Path) -> None:
    db_path = tmp_path / "prophex.db"
    created = SQLiteStorage(db_path)
    created.initialize()
    created.upsert_chat_session(
        session_id="s1",
        title="会话",
        model=None,
        web_enabled=False,
        created_at="2026-11-07T00:00:00+00:00",
        updated_at="2026-11-07T00:00:00+00:00",
    )
    created.append_chat_event(
        session_id="s1",
        seq=1,
        event_id="e1",
        event_type="user/message",
        payload_json=json.dumps({"message_id": "m1", "content": "问题"}),
        created_at="2026-11-07T00:00:00+00:00",
    )
    created.close()

    # 把库形状退回 v22：去掉 v23 才有的列，并把迁移账本改成 v22。
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("ALTER TABLE chat_events DROP COLUMN format_version")
        connection.execute("UPDATE migration_state SET version = 22 WHERE schema_name = 'gateway'")
        connection.commit()
    finally:
        connection.close()

    upgraded = SQLiteStorage(db_path)
    upgraded.initialize()
    try:
        assert upgraded.get_migration_state().version == GATEWAY_MIGRATIONS[-1].version
        rows = upgraded.list_chat_events("s1")
        assert len(rows) == 1
        assert int(rows[0]["format_version"]) == 1
        assert json.loads(str(rows[0]["payload_json"]))["content"] == "问题"
    finally:
        upgraded.close()


def test_chat_session_crud_roundtrip(storage: SQLiteStorage) -> None:
    storage.upsert_chat_session(
        session_id="s1",
        title="第一会话",
        model=None,
        web_enabled=False,
        created_at="2026-11-07T00:00:00+00:00",
        updated_at="2026-11-07T00:00:00+00:00",
    )
    storage.upsert_chat_session(
        session_id="s2",
        title="第二会话",
        model="deepseek-v4-pro",
        web_enabled=True,
        created_at="2026-11-07T00:01:00+00:00",
        updated_at="2026-11-07T00:02:00+00:00",
    )

    row = storage.get_chat_session("s2")
    assert row is not None
    assert dict(row) == {
        "session_id": "s2",
        "title": "第二会话",
        "model": "deepseek-v4-pro",
        "web_enabled": 1,
        "created_at": "2026-11-07T00:01:00+00:00",
        "updated_at": "2026-11-07T00:02:00+00:00",
    }
    assert storage.get_chat_session("missing") is None

    # 列表按 updated_at DESC：最近更新的在前。
    listed = storage.list_chat_sessions(limit=10, offset=0)
    assert [str(item["session_id"]) for item in listed] == ["s2", "s1"]
    # 分页真的分页。
    assert [str(item["session_id"]) for item in storage.list_chat_sessions(limit=1, offset=1)] == [
        "s1"
    ]

    # 读改写后的整体 upsert 更新可变字段、保留 created_at。
    storage.upsert_chat_session(
        session_id="s1",
        title="改名",
        model="deepseek-flash",
        web_enabled=True,
        created_at="2026-11-07T00:00:00+00:00",
        updated_at="2026-11-07T00:03:00+00:00",
    )
    renamed = storage.get_chat_session("s1")
    assert renamed is not None
    assert str(renamed["title"]) == "改名"
    assert str(renamed["created_at"]) == "2026-11-07T00:00:00+00:00"

    storage.delete_chat_session("s1")
    assert storage.get_chat_session("s1") is None


def test_chat_events_are_append_only_and_monotonic(storage: SQLiteStorage) -> None:
    storage.upsert_chat_session(
        session_id="s1",
        title="会话",
        model=None,
        web_enabled=False,
        created_at="2026-11-07T00:00:00+00:00",
        updated_at="2026-11-07T00:00:00+00:00",
    )
    # seq 从 1 起（与 runtime_task_events 同一约定）：after_seq=0 才能全量重放。
    for seq in range(1, 4):
        storage.append_chat_event(
            session_id="s1",
            seq=seq,
            event_id=f"e{seq}",
            event_type="turn/start",
            payload_json=json.dumps({"turn_id": "t1"}),
            created_at="2026-11-07T00:00:0%d+00:00" % seq,
        )

    assert storage.max_chat_event_seq("s1") == 3
    assert storage.max_chat_event_seq("empty") == 0

    rows = storage.list_chat_events("s1")
    assert [int(row["seq"]) for row in rows] == [1, 2, 3]
    # after_seq 只取其后的事件（续传语义）；0 = 全量。
    assert [int(row["seq"]) for row in storage.list_chat_events("s1", after_seq=2)] == [3]

    # 同一 seq 重复追加 = 主键冲突，不是静默覆盖。
    with pytest.raises(sqlite3.IntegrityError):
        storage.append_chat_event(
            session_id="s1",
            seq=2,
            event_id="e-dup",
            event_type="turn/start",
            payload_json="{}",
            created_at="2026-11-07T00:00:09+00:00",
        )

    # 冲突之后同线程连接上不得残留隐式事务：statement 抛错不回滚的话，
    # 复用的线程继续持有 WAL 写锁，其他线程的写会 busy 到超时再报 locked。
    with storage.read_connection() as conn:
        assert conn.in_transaction is False
    storage.append_chat_event(
        session_id="s1",
        seq=4,
        event_id="e4-after-failure",
        event_type="turn/start",
        payload_json="{}",
        created_at="2026-11-07T00:00:10+00:00",
    )
    assert storage.max_chat_event_seq("s1") == 4


def test_chat_events_require_their_session(storage: SQLiteStorage) -> None:
    """外键开着：给不存在的会话追加事件当场失败，不留孤儿事件。"""
    with pytest.raises(sqlite3.IntegrityError):
        storage.append_chat_event(
            session_id="ghost",
            seq=0,
            event_id="e0",
            event_type="user/message",
            payload_json="{}",
            created_at="2026-11-07T00:00:00+00:00",
        )


def test_deleting_a_session_removes_its_events(storage: SQLiteStorage) -> None:
    storage.upsert_chat_session(
        session_id="s1",
        title="会话",
        model=None,
        web_enabled=False,
        created_at="2026-11-07T00:00:00+00:00",
        updated_at="2026-11-07T00:00:00+00:00",
    )
    storage.append_chat_event(
        session_id="s1",
        seq=0,
        event_id="e0",
        event_type="user/message",
        payload_json="{}",
        created_at="2026-11-07T00:00:00+00:00",
    )

    storage.delete_chat_session("s1")

    assert storage.max_chat_event_seq("s1") == 0
    assert storage.list_chat_events("s1") == []


def _chat_enabled_app_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AppSettings:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "chat-schema-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    return AppSettings.load()


def test_chat_model_section_roundtrips_through_save_and_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """保存带值的 chat_model 段，重启（重新 initialize）后原样读回。"""
    app_settings = _chat_enabled_app_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()

    payload = SettingsUpdateRequest.model_validate(service.get().model_dump())
    payload.chat_model = payload.chat_model.model_copy(
        update={"model": "deepseek-v4-pro", "thinking_level": "max"}
    )
    service.update(payload)

    reloaded = SettingsService(storage, app_settings)
    reloaded.initialize()
    chat = reloaded.get().chat_model
    assert (chat.model, chat.thinking_level) == ("deepseek-v4-pro", "max")
    storage.close()


def test_old_payload_without_chat_model_materializes_concrete_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """升级路径：旧库没有 chat_model 段，读成 DSH 对齐的 Chat 默认，且不算"带不回来"。"""
    app_settings = _chat_enabled_app_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps({"model": {"model": "deepseek-flash"}, "system": {"language": "zh-CN"}})
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.chat_model.model_dump() == {
        "model": "deepseek-flash",
        "thinking_level": "high",
    }
    assert settings.capabilities.settings_payload_unrecoverable is False
    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    assert persisted["chat_model"]["thinking_level"] == "high"
    storage.close()


def test_old_payload_with_null_chat_fields_materializes_the_same_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧 `chat_model` 段里的 NULL 字段按 Chat 默认补齐并持久化，不继承分析模型。"""
    app_settings = _chat_enabled_app_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps(
        {
            "model": {"model": "deepseek-flash", "temperature": "0.1"},
            "system": {"language": "zh-CN"},
            "chat_model": {
                "model": None,
                "thinking_level": None,
                "temperature": None,
                "top_p": None,
                "max_tokens": None,
                "thinking_mode": None,
                "reasoning_effort": None,
            },
        }
    )
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.chat_model.model_dump() == {
        "model": "deepseek-flash",
        "thinking_level": "high",
    }
    assert settings.capabilities.settings_payload_unrecoverable is False
    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    assert persisted["chat_model"]["thinking_level"] == "high"
    storage.close()


def test_old_chat_thinking_fields_merge_into_one_level(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings = _chat_enabled_app_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps(
        {
            "model": {"model": "deepseek-flash"},
            "system": {"language": "zh-CN"},
            "chat_model": {
                "model": "deepseek-v4-pro",
                "thinking_mode": "on",
                "reasoning_effort": "low",
            },
        }
    )
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    chat = service.get().chat_model
    assert (chat.model, chat.thinking_level) == ("deepseek-v4-pro", "low")
    assert "thinking_mode" not in chat.model_dump()
    storage.close()


def test_corrupt_chat_model_section_flags_unrecoverable_and_keeps_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """chat_model 段坏掉：它自己回默认值、别的段保住、那一行不回写——分段回落同一纪律。"""
    app_settings = _chat_enabled_app_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps(
        {
            "model": {"model": "deepseek-flash", "temperature": "1.0"},
            "system": {"language": "zh-CN", "gateway_sync_interval_seconds": 45},
            "chat_model": {"thinking_level": "medium"},
        }
    )
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    settings = service.get()
    assert settings.chat_model.thinking_level == "high", "坏段回 Chat 默认值"
    assert settings.system.gateway_sync_interval_seconds == 45, "别的段保住"
    assert storage.get_settings_payload("global") == stored, "那一行原样留着"
    assert settings.capabilities.settings_payload_unrecoverable is True
    storage.close()


def test_chat_untitled_titles_migration_normalizes_synthesized_defaults() -> None:
    """v32：旧版写进标题列的合成文案（「新会话」/「图片」）归到未命名哨兵。

    未命名 = 空串；默认名由界面按语言渲染。用户自己起的名字原样保留。"""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE chat_sessions (
            session_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            model TEXT,
            web_enabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    connection.executemany(
        "INSERT INTO chat_sessions (session_id, title, model, created_at, updated_at)"
        " VALUES (?, ?, 'deepseek-flash', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')",
        [
            ("s_default", "新会话"),
            ("s_image", "图片"),
            ("s_named", "帮我看看 BTC"),
            ("s_already_empty", ""),
        ],
    )

    _apply_chat_untitled_titles(connection)

    titles = {
        str(row["session_id"]): str(row["title"])
        for row in connection.execute("SELECT session_id, title FROM chat_sessions")
    }
    assert titles == {
        "s_default": "",
        "s_image": "",
        "s_named": "帮我看看 BTC",
        "s_already_empty": "",
    }
