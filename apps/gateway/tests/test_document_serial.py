"""报告与战略研报自动归档编号（v41 迁移、历史回填、幂等覆盖与删档不回退）测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from prophex_gateway.contracts.generated import (
    ReportStatus,
)
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.research import ResearchDocument
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS
from prophex_gateway.services.report.report_service import ReportService


def _make_report(
    report_id: str, created_at: datetime, *, status: ReportStatus = "completed"
) -> AnalysisReport:
    return AnalysisReport(
        report_id=report_id,
        task_id=f"task_{report_id}",
        symbol="BTCUSDT",
        status=status,
        created_at=created_at,
        updated_at=created_at,
    )


def _make_research_doc(research_id: str, created_at: datetime) -> ResearchDocument:
    return ResearchDocument(
        research_id=research_id,
        lens="panoramic_macro",
        symbol=None,
        output_language="zh-CN",
        title="宏观体制观察",
        question="评估流动性",
        status="finalized",
        web_enabled=False,
        executive_summary="紧缩承压。",
        created_at=created_at,
        updated_at=created_at,
    )


def test_migration_v41_backfills_legacy_reports_and_research_docs_in_created_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "prophex.db"
    v40_migrations = tuple(m for m in GATEWAY_MIGRATIONS if m.version <= 40)
    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", v40_migrations)

    legacy_storage = SQLiteStorage(db_path)
    legacy_storage.initialize()
    try:
        t1 = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
        t2 = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
        t3 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
        report_service = ReportService(legacy_storage)
        report_service.save(_make_report("rpt_b", t2))
        report_service.save(_make_report("rpt_a", t1))
        report_service.save(_make_report("rpt_c", t3))
        with legacy_storage.write_connection() as conn:
            for doc in (
                _make_research_doc("res_2", t2),
                _make_research_doc("res_1", t1),
            ):
                conn.execute(
                    """
                    INSERT INTO research_documents (
                        research_id, lens, symbol, title, status, payload_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc.research_id,
                        doc.lens,
                        doc.symbol,
                        doc.title,
                        doc.status,
                        doc.model_dump_json(),
                        doc.created_at.isoformat(),
                        doc.updated_at.isoformat(),
                    ),
                )
            conn.commit()
    finally:
        legacy_storage.close()

    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", GATEWAY_MIGRATIONS)
    upgraded = SQLiteStorage(db_path)
    upgraded.initialize()
    try:
        assert upgraded.get_migration_state().version == GATEWAY_MIGRATIONS[-1].version
        report_service = ReportService(upgraded)
        assert report_service.get("rpt_a").document_no == "PX-TA-20261210-001"
        assert report_service.get("rpt_b").document_no == "PX-TA-20261210-002"
        assert report_service.get("rpt_c").document_no == "PX-TA-20261211-001"

        listed, total = report_service.list(limit=10, offset=0)
        assert total == 3
        by_id = {item.report_id: item.document_no for item in listed}
        assert by_id == {
            "rpt_a": "PX-TA-20261210-001",
            "rpt_b": "PX-TA-20261210-002",
            "rpt_c": "PX-TA-20261211-001",
        }

        # 升级后同日新增报告接着从 003 递增，绝不撞号。
        saved_new = report_service.save(
            _make_report("rpt_d", datetime(2026, 12, 10, 20, 0, tzinfo=UTC))
        )
        assert saved_new.document_no == "PX-TA-20261210-003"

        repo = ResearchRepository(upgraded)
        doc1 = repo.get_document("res_1")
        doc2 = repo.get_document("res_2")
        assert doc1 is not None and doc1.document_no == "PX-SR-20261210-001"
        assert doc2 is not None and doc2.document_no == "PX-SR-20261210-002"
        summaries = {item.research_id: item.document_no for item in repo.list_document_summaries()}
        assert summaries == {
            "res_1": "PX-SR-20261210-001",
            "res_2": "PX-SR-20261210-002",
        }
    finally:
        upgraded.close()


def test_document_serial_preserves_number_on_overwrite_and_never_reuses_deleted_numbers(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        report_service = ReportService(storage)
        t0 = datetime(2026, 12, 11, 8, 0, tzinfo=UTC)
        t1 = datetime(2026, 12, 11, 8, 5, tzinfo=UTC)

        partial = report_service.save(_make_report("rpt_1", t0, status="partial"))
        assert partial.document_no == "PX-TA-20261211-001"

        # 终稿覆盖同一份报告的检查点：保持原归档编号不变，不消耗新序号。
        finalized = report_service.save(_make_report("rpt_1", t1, status="completed"))
        assert finalized.document_no == "PX-TA-20261211-001"
        assert report_service.get("rpt_1").document_no == "PX-TA-20261211-001"

        # 删除 001 后再新建同日报告，编号必须单调推进至 002。
        report_service.delete("rpt_1")
        second = report_service.save(_make_report("rpt_2", t1, status="completed"))
        assert second.document_no == "PX-TA-20261211-002"

        # 战略研报同样满足幂等覆写与删档不回退。
        repo = ResearchRepository(storage)
        res1 = repo.save_document(_make_research_doc("res_a", t0))
        assert res1.document_no == "PX-SR-20261211-001"
        res1_updated = repo.save_document(
            res1.model_copy(update={"title": "更新标题", "updated_at": t1})
        )
        assert res1_updated.document_no == "PX-SR-20261211-001"
        repo.delete_document("res_a")
        res2 = repo.save_document(_make_research_doc("res_b", t1))
        assert res2.document_no == "PX-SR-20261211-002"
    finally:
        storage.close()
