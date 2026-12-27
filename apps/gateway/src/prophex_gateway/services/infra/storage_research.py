"""报告用户决定、研究文档与战略基线卡的 SQLite 仓储。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from prophex_gateway.contracts.generated import (
    ReportUserDecisionStatus,
    ResearchLensId,
    StrategicGuardrailStatus,
)
from prophex_gateway.models.research import (
    ReportUserDecision,
    ResearchDocument,
    ResearchDocumentSummaryItem,
    StrategicAnchorCard,
)
from prophex_gateway.services.infra.document_serial import allocate_document_no
from prophex_gateway.services.infra.protocols import StorageConnections


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


class ResearchRepository:
    """隔离 `report_decisions`、`research_documents` 与 `strategic_anchors` 表读写。"""

    def __init__(self, storage: StorageConnections) -> None:
        self._storage = storage

    # ── 报告用户决定便签 ─────────────────────────────────────────────────

    def get_report_decision(self, report_id: str) -> ReportUserDecision | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT report_id, status, note, updated_at FROM report_decisions WHERE report_id = ?",
                (report_id,),
            ).fetchone()
        if row is None:
            return None
        return ReportUserDecision(
            report_id=str(row["report_id"]),
            status=row["status"],
            note=row["note"],
            updated_at=_parse_iso(str(row["updated_at"])),
        )

    def list_report_decisions(
        self, report_ids: list[str] | None = None
    ) -> dict[str, ReportUserDecision]:
        with self._storage.read_connection() as conn:
            if report_ids is not None:
                if not report_ids:
                    return {}
                placeholders = ",".join("?" for _ in report_ids)
                rows = conn.execute(
                    f"SELECT report_id, status, note, updated_at FROM report_decisions "
                    f"WHERE report_id IN ({placeholders})",
                    report_ids,
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT report_id, status, note, updated_at FROM report_decisions"
                ).fetchall()
        result: dict[str, ReportUserDecision] = {}
        for row in rows:
            rid = str(row["report_id"])
            result[rid] = ReportUserDecision(
                report_id=rid,
                status=row["status"],
                note=row["note"],
                updated_at=_parse_iso(str(row["updated_at"])),
            )
        return result

    def upsert_report_decision(
        self,
        *,
        report_id: str,
        status: ReportUserDecisionStatus,
        note: str | None,
        updated_at: datetime,
    ) -> ReportUserDecision:
        cleaned_note = note.strip() if isinstance(note, str) and note.strip() else None
        iso_now = updated_at.astimezone(UTC).isoformat()
        with self._storage.write_connection() as conn:
            conn.execute(
                """
                INSERT INTO report_decisions (report_id, status, note, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(report_id) DO UPDATE SET
                  status = excluded.status,
                  note = excluded.note,
                  updated_at = excluded.updated_at
                """,
                (report_id, status, cleaned_note, iso_now),
            )
            conn.commit()
        return ReportUserDecision(
            report_id=report_id,
            status=status,
            note=cleaned_note,
            updated_at=updated_at.astimezone(UTC),
        )

    def delete_report_decision(self, report_id: str) -> bool:
        with self._storage.write_connection() as conn:
            cur = conn.execute(
                "DELETE FROM report_decisions WHERE report_id = ?",
                (report_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    # ── 研究文档 ────────────────────────────────────────────────────────

    def save_document(self, doc: ResearchDocument) -> ResearchDocument:
        created_iso = doc.created_at.astimezone(UTC).isoformat()
        updated_iso = doc.updated_at.astimezone(UTC).isoformat()
        with self._storage.write_connection() as conn:
            existing = conn.execute(
                "SELECT document_no FROM research_documents WHERE research_id = ?",
                (doc.research_id,),
            ).fetchone()
            existing_doc_no = (
                str(existing["document_no"])
                if existing is not None and existing["document_no"] is not None
                else None
            )
            resolved_doc_no = existing_doc_no or doc.document_no
            if resolved_doc_no is None:
                resolved_doc_no = allocate_document_no(
                    conn, doc_kind="SR", created_at_iso=created_iso
                )
            if doc.document_no != resolved_doc_no:
                doc = doc.model_copy(update={"document_no": resolved_doc_no})
            payload_json = doc.model_dump_json()
            conn.execute(
                """
                INSERT INTO research_documents (
                    research_id, document_no, lens, symbol, title, status,
                    payload_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(research_id) DO UPDATE SET
                  document_no = COALESCE(research_documents.document_no, excluded.document_no),
                  lens = excluded.lens,
                  symbol = excluded.symbol,
                  title = excluded.title,
                  status = excluded.status,
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at
                """,
                (
                    doc.research_id,
                    doc.document_no,
                    doc.lens,
                    doc.symbol,
                    doc.title,
                    doc.status,
                    payload_json,
                    created_iso,
                    updated_iso,
                ),
            )
            if doc.anchor is not None:
                self._upsert_anchor_in_conn(conn, doc.anchor)
            conn.commit()
        return doc

    def get_document(self, research_id: str) -> ResearchDocument | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT document_no, payload_json FROM research_documents WHERE research_id = ?",
                (research_id,),
            ).fetchone()
            if row is None:
                return None
            doc = ResearchDocument.model_validate_json(str(row["payload_json"]))
            if doc.document_no is None and row["document_no"] is not None:
                doc = doc.model_copy(update={"document_no": str(row["document_no"])})
            anchor_row = conn.execute(
                "SELECT payload_json FROM strategic_anchors WHERE research_id = ? LIMIT 1",
                (research_id,),
            ).fetchone()
            if anchor_row is not None:
                doc = doc.model_copy(
                    update={
                        "anchor": StrategicAnchorCard.model_validate_json(
                            str(anchor_row["payload_json"])
                        )
                    }
                )
        return doc

    def list_document_summaries(
        self, *, symbol: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[ResearchDocumentSummaryItem]:
        clauses: list[str] = []
        params: list[object] = []
        if symbol:
            clauses.append("(d.symbol = ? OR d.symbol IS NULL)")
            params.append(symbol.upper())
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.extend([limit, offset])
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    d.research_id,
                    d.document_no,
                    d.lens,
                    d.symbol,
                    d.title,
                    d.status,
                    d.updated_at,
                    COALESCE((
                        SELECT MAX(a.is_active) FROM strategic_anchors a
                        WHERE a.research_id = d.research_id
                    ), 0) AS anchor_active,
                    (
                        SELECT a.guardrail_status FROM strategic_anchors a
                        WHERE a.research_id = d.research_id
                        ORDER BY a.is_active DESC, a.updated_at DESC
                        LIMIT 1
                    ) AS guardrail_status
                FROM research_documents d
                {where_sql}
                ORDER BY d.updated_at DESC, d.research_id DESC
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
        items: list[ResearchDocumentSummaryItem] = []
        for row in rows:
            lens_val: ResearchLensId = row["lens"]
            guardrail_val: StrategicGuardrailStatus | None = row["guardrail_status"]
            items.append(
                ResearchDocumentSummaryItem(
                    research_id=str(row["research_id"]),
                    document_no=str(row["document_no"]) if row["document_no"] is not None else None,
                    lens=lens_val,
                    symbol=row["symbol"],
                    title=str(row["title"]),
                    status=row["status"],
                    anchor_active=bool(row["anchor_active"]),
                    guardrail_status=guardrail_val,
                    updated_at=_parse_iso(str(row["updated_at"])),
                )
            )
        return items

    def count_documents(self, *, symbol: str | None = None) -> int:
        clauses: list[str] = []
        params: list[object] = []
        if symbol:
            clauses.append("(symbol = ? OR symbol IS NULL)")
            params.append(symbol.upper())
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._storage.read_connection() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM research_documents {where_sql}",
                params,
            ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def delete_document(self, research_id: str) -> bool:
        with self._storage.write_connection() as conn:
            cur = conn.execute(
                "DELETE FROM research_documents WHERE research_id = ?",
                (research_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    # ── 战略基线卡 ──────────────────────────────────────────────────────

    def _upsert_anchor_in_conn(self, conn: sqlite3.Connection, anchor: StrategicAnchorCard) -> None:
        iso_now = anchor.updated_at.astimezone(UTC).isoformat()
        conn.execute(
            """
            INSERT INTO strategic_anchors (
                anchor_id, research_id, symbol, is_active, guardrail_status, payload_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(anchor_id) DO UPDATE SET
              symbol = excluded.symbol,
              is_active = excluded.is_active,
              guardrail_status = excluded.guardrail_status,
              payload_json = excluded.payload_json,
              updated_at = excluded.updated_at
            """,
            (
                anchor.anchor_id,
                anchor.research_id,
                anchor.symbol,
                1 if anchor.is_active else 0,
                anchor.guardrail_status,
                anchor.model_dump_json(),
                iso_now,
            ),
        )

    def get_anchor(self, anchor_id: str) -> StrategicAnchorCard | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM strategic_anchors WHERE anchor_id = ?",
                (anchor_id,),
            ).fetchone()
        if row is None:
            return None
        return StrategicAnchorCard.model_validate_json(str(row["payload_json"]))

    def save_anchor(self, anchor: StrategicAnchorCard, *, deactivate_peers: bool = False) -> None:
        with self._storage.write_connection() as conn:
            if deactivate_peers and anchor.is_active:
                # 同一作用域（同标的，或同为全局）仅允许一张生效战略基线卡，防止冲突注入。
                if anchor.symbol is None:
                    rows = conn.execute(
                        "SELECT payload_json FROM strategic_anchors "
                        "WHERE is_active = 1 AND symbol IS NULL AND anchor_id != ?",
                        (anchor.anchor_id,),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT payload_json FROM strategic_anchors "
                        "WHERE is_active = 1 AND symbol = ? AND anchor_id != ?",
                        (anchor.symbol, anchor.anchor_id),
                    ).fetchall()
                for row in rows:
                    peer = StrategicAnchorCard.model_validate_json(str(row["payload_json"]))
                    deactivated = peer.model_copy(
                        update={
                            "is_active": False,
                            "guardrail_status": (
                                "inactive"
                                if peer.guardrail_status == "active"
                                else peer.guardrail_status
                            ),
                            "updated_at": anchor.updated_at,
                        }
                    )
                    self._upsert_anchor_in_conn(conn, deactivated)
            self._upsert_anchor_in_conn(conn, anchor)
            conn.commit()

    def list_active_anchors(self, *, symbol: str | None = None) -> list[StrategicAnchorCard]:
        with self._storage.read_connection() as conn:
            if symbol:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM strategic_anchors
                    WHERE is_active = 1 AND (symbol = ? OR symbol IS NULL)
                    ORDER BY CASE WHEN symbol = ? THEN 0 ELSE 1 END, updated_at DESC
                    """,
                    (symbol.upper(), symbol.upper()),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM strategic_anchors
                    WHERE is_active = 1
                    ORDER BY updated_at DESC
                    """
                ).fetchall()
        return [StrategicAnchorCard.model_validate_json(str(row["payload_json"])) for row in rows]
