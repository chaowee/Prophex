from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import List

from pydantic import ValidationError

from prophex_gateway.models.report_inputs import ReportInputSnapshot, ReportInputsResponse
from prophex_gateway.models.reports import AnalysisReport, ReportListItem
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_reports import (
    build_report_list_item,
    decode_report_payload,
    read_report_created_at,
    serialize_report_list_item,
    upsert_report_in_transaction,
)
from prophex_gateway.services.report.report_read_sanitizer import sanitize_loaded_report

logger = logging.getLogger(__name__)
_TRANSIENT_REPORT_FIELDS: set[str] = {"older_report_id", "newer_report_id"}


class ReportService:
    """Persists the minimal public report record and its shared input snapshot."""

    def __init__(
        self,
        storage: SQLiteStorage,
        *,
        on_deleted: Callable[[str], None] | None = None,
    ) -> None:
        self._storage = storage
        self._on_deleted = on_deleted

    def set_on_deleted(self, callback: Callable[[str], None] | None) -> None:
        self._on_deleted = callback

    def save(
        self,
        report: AnalysisReport,
        *,
        inputs: ReportInputSnapshot | None = None,
    ) -> AnalysisReport:
        """保存报告与输入快照于同一事务，终稿覆盖检查点时保留首建时间。"""
        with self._storage.write_connection() as conn:
            existing_created_at = read_report_created_at(conn, report.report_id)
            if existing_created_at is not None and report.created_at != existing_created_at:
                report = report.model_copy(update={"created_at": existing_created_at})
            inputs_json = (
                json.dumps(inputs.model_dump(mode="json"), ensure_ascii=True)
                if inputs is not None
                else None
            )
            upsert_report_in_transaction(
                conn,
                report_id=report.report_id,
                task_id=report.task_id,
                symbol=report.symbol,
                status=report.status,
                payload_json=json.dumps(
                    report.model_dump(mode="json", exclude=_TRANSIENT_REPORT_FIELDS),
                    ensure_ascii=True,
                ),
                inputs_json=inputs_json,
                summary_json=serialize_report_list_item(report),
                reference_report_id=(
                    report.reference.report_id if report.reference is not None else None
                ),
                created_at_iso=report.created_at.isoformat(),
                updated_at_iso=report.updated_at.isoformat(),
            )
            conn.commit()
        return report

    def get_inputs(self, report_id: str) -> ReportInputsResponse:
        """读输入快照：没有行与读不出分开说。"""
        payload = self._storage.get_report_input(report_id)
        if payload is None:
            return ReportInputsResponse(
                report_id=report_id,
                available=False,
                unavailable_reason="not_captured",
            )
        try:
            snapshot = ReportInputSnapshot.model_validate_json(payload)
        except (ValueError, ValidationError) as exc:
            logger.warning("unreadable report inputs for report_id=%s: %s", report_id, exc)
            return ReportInputsResponse(
                report_id=report_id,
                available=False,
                unavailable_reason="unreadable",
            )
        if snapshot.report_id != report_id:
            logger.warning(
                "report inputs identity mismatch: row=%s payload=%s", report_id, snapshot.report_id
            )
            return ReportInputsResponse(
                report_id=report_id,
                available=False,
                unavailable_reason="unreadable",
            )
        return ReportInputsResponse(report_id=report_id, available=True, snapshot=snapshot)

    def get(self, report_id: str) -> AnalysisReport:
        loaded = self._storage.get_report_with_neighbors(report_id)
        if loaded is None:
            raise KeyError(report_id)
        payload, older_id, newer_id = loaded
        try:
            report = self._decode_payload(payload)
        except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
            logger.warning("unreadable report payload for report_id=%s: %s", report_id, exc)
            raise KeyError(report_id) from exc
        return report.model_copy(update={"older_report_id": older_id, "newer_report_id": newer_id})

    def delete(self, report_id: str) -> None:
        """原子检查存在性与接力引用并删除报告及其输入快照与关联提醒。"""
        self._storage.delete_report_and_history(report_id, strict=True)
        if self._on_deleted is not None:
            self._on_deleted(report_id)

    def list(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        symbol: str | None = None,
    ) -> tuple[List[ReportListItem], int]:
        raw_rows, total = self._storage.list_report_page(limit=limit, offset=offset, symbol=symbol)
        items: List[ReportListItem] = []
        adjusted_total = total
        for row_report_id, raw_item in raw_rows:
            try:
                items.append(ReportListItem.model_validate_json(raw_item))
            except (ValueError, ValidationError) as exc:
                logger.warning(
                    "corrupt summary_json for report_id=%s; falling back to payload_json: %s",
                    row_report_id,
                    exc,
                )
                payload = self._storage.get_report_payload(row_report_id)
                if payload is None:
                    adjusted_total = max(0, adjusted_total - 1)
                    continue
                try:
                    items.append(build_report_list_item(self._decode_payload(payload)))
                except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as decode_exc:
                    logger.warning(
                        "skipping unreadable report row report_id=%s: %s",
                        row_report_id,
                        decode_exc,
                    )
                    adjusted_total = max(0, adjusted_total - 1)
        return items, adjusted_total

    def latest_for_symbol(
        self,
        symbol: str,
        *,
        statuses: set[str] | None = None,
    ) -> AnalysisReport | None:
        payload = self._storage.latest_report_payload(symbol=symbol, statuses=statuses)
        if payload is None:
            return None
        try:
            return self._decode_payload(payload)
        except (json.JSONDecodeError, TypeError, ValueError, ValidationError):
            return None

    @staticmethod
    def _decode_payload(payload: str) -> AnalysisReport:
        return sanitize_loaded_report(decode_report_payload(payload))
