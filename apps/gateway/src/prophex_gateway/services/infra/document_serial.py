"""报告与战略研报自动归档编号（按 UTC 自然日单调递增，删档不回退）。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Literal

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

DocSerialKind = Literal["TA", "SR"]

DOCUMENT_SERIAL_PREFIX = "PX"


def ensure_document_serial_schema(conn: sqlite3.Connection) -> None:
    """创建报告编号单调计数器表（每个自然日、每类报告各自递增）。"""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS document_serial_counters (
            doc_kind TEXT NOT NULL CHECK (doc_kind IN ('TA', 'SR')),
            date_key TEXT NOT NULL,
            last_seq INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (doc_kind, date_key)
        )
        """
    )


def date_key_from_datetime(value: datetime) -> str:
    """按 UTC 自然日生成 YYYYMMDD 键，与导出文件日期口径保持一致。"""
    normalized = value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.strftime("%Y%m%d")


def date_key_from_iso(iso_text: str, *, clock: Clock = SYSTEM_CLOCK) -> str:
    """从 ISO 时间戳提取 UTC YYYYMMDD；若历史脏时间无法解析则回落当前 UTC 自然日。"""
    try:
        parsed = datetime.fromisoformat(iso_text.replace("Z", "+00:00"))
        return date_key_from_datetime(parsed)
    except ValueError:
        return date_key_from_datetime(clock.now())


def format_document_no(doc_kind: DocSerialKind, date_key: str, seq: int) -> str:
    """格式化只读归档编号，例如 `PX-TA-20261211-001` / `PX-SR-20261211-001`。"""
    return f"{DOCUMENT_SERIAL_PREFIX}-{doc_kind}-{date_key}-{seq:03d}"


def allocate_document_no(
    conn: sqlite3.Connection,
    *,
    doc_kind: DocSerialKind,
    created_at_iso: str,
    clock: Clock = SYSTEM_CLOCK,
) -> str:
    """在调用方已有写事务内原子分配下一编号；删除原文档不回退计数器。"""
    date_key = date_key_from_iso(created_at_iso, clock=clock)
    row = conn.execute(
        """
        INSERT INTO document_serial_counters (doc_kind, date_key, last_seq)
        VALUES (?, ?, 1)
        ON CONFLICT(doc_kind, date_key) DO UPDATE SET
          last_seq = document_serial_counters.last_seq + 1
        RETURNING last_seq
        """,
        (doc_kind, date_key),
    ).fetchone()
    seq = 1 if row is None else int(row[0])
    return format_document_no(doc_kind, date_key, seq)
