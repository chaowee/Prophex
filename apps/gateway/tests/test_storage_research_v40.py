"""v40 迁移与 ResearchRepository（report_decisions / research_documents / strategic_anchors）单测。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from prophex_gateway.models.research import (
    ResearchDocument,
    ResearchSection,
    StrategicAnchorCard,
    StrategicZoneBand,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_research import ResearchRepository


def _now() -> datetime:
    return datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _make_storage(tmp_path: Path) -> SQLiteStorage:
    storage = SQLiteStorage(tmp_path / "gateway.db")
    storage.initialize()
    return storage


def test_v40_migration_creates_research_and_decision_tables(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    try:
        state = storage.get_migration_state()
        assert state.version >= 40
        assert state.status == "applied"
        with storage.read_connection() as conn:
            names = {
                str(row["name"])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
        assert {"report_decisions", "research_documents", "strategic_anchors"} <= names
    finally:
        storage.close()


def test_report_decision_crud_is_isolated_and_clean(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    repo = ResearchRepository(storage)
    try:
        storage.upsert_report_payload(
            report_id="rpt_001",
            task_id="task_001",
            symbol="BTCUSDT",
            status="completed",
            payload_json="{}",
        )
        assert repo.get_report_decision("rpt_missing") is None
        saved = repo.upsert_report_decision(
            report_id="rpt_001",
            status="adopted",
            note="  按右侧回踩计划执行  ",
            updated_at=_now(),
        )
        assert saved.report_id == "rpt_001"
        assert saved.status == "adopted"
        assert saved.note == "按右侧回踩计划执行"

        loaded = repo.get_report_decision("rpt_001")
        assert loaded is not None
        assert loaded.status == "adopted"
        assert loaded.note == "按右侧回踩计划执行"

        updated = repo.upsert_report_decision(
            report_id="rpt_001",
            status="adjusted",
            note="半仓入场",
            updated_at=_now() + timedelta(hours=1),
        )
        assert updated.status == "adjusted"
        assert updated.note == "半仓入场"

        by_id = repo.list_report_decisions(["rpt_001", "rpt_002"])
        assert list(by_id.keys()) == ["rpt_001"]
        assert by_id["rpt_001"].status == "adjusted"

        assert repo.delete_report_decision("rpt_001") is True
        assert repo.delete_report_decision("rpt_001") is False
        assert repo.get_report_decision("rpt_001") is None
    finally:
        storage.close()


def test_research_document_and_single_active_anchor_per_scope(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    repo = ResearchRepository(storage)
    try:
        t0 = _now()
        doc = ResearchDocument(
            research_id="res_001",
            lens="macro_regime",
            symbol="BTCUSDT",
            title="BTC 宏观与筹码研究",
            question="当前流动性体制如何？",
            executive_summary="紧缩缓和但上方筹码密集。",
            sections=[
                ResearchSection(
                    section_id="sec_1",
                    heading="一、宏观约束",
                    body="10Y 实际利率回落。",
                    cited_card_ids=["ev_macro_regime"],
                )
            ],
            created_at=t0,
            updated_at=t0,
        )
        repo.save_document(doc)
        loaded_doc = repo.get_document("res_001")
        assert loaded_doc is not None
        assert loaded_doc.title == "BTC 宏观与筹码研究"
        assert len(loaded_doc.sections) == 1

        btc_a1 = StrategicAnchorCard(
            anchor_id="anc_btc_1",
            research_id="res_001",
            symbol="BTCUSDT",
            title="BTC 旧基线",
            regime_label="crypto_independent",
            strategic_bias="bullish",
            thesis="回踩承接。",
            key_zones=[
                StrategicZoneBand(
                    role="support", label="强支撑", price_low="62000", price_high="63500"
                )
            ],
            invalidation_price="59500",
            invalidation_direction="below",
            is_active=True,
            guardrail_status="active",
            updated_at=t0,
        )
        global_a = StrategicAnchorCard(
            anchor_id="anc_global",
            research_id="res_001",
            symbol=None,
            title="全局宏观基线",
            regime_label="equity_risk_sync",
            strategic_bias="neutral",
            thesis="等待 CPI。",
            is_active=True,
            guardrail_status="active",
            updated_at=t0,
        )
        repo.save_anchor(btc_a1, deactivate_peers=True)
        repo.save_anchor(global_a, deactivate_peers=True)

        btc_a2 = btc_a1.model_copy(
            update={
                "anchor_id": "anc_btc_2",
                "title": "BTC 新基线",
                "updated_at": t0 + timedelta(minutes=5),
            }
        )
        repo.save_anchor(btc_a2, deactivate_peers=True)

        old_reloaded = repo.get_anchor("anc_btc_1")
        assert old_reloaded is not None
        assert old_reloaded.is_active is False
        assert old_reloaded.guardrail_status == "inactive"

        active_btc = repo.list_active_anchors(symbol="BTCUSDT")
        assert [item.anchor_id for item in active_btc] == ["anc_btc_2", "anc_global"]

        summaries = repo.list_document_summaries(symbol="BTCUSDT")
        assert len(summaries) == 1
        assert summaries[0].anchor_active is True

        assert repo.delete_document("res_001") is True
        assert repo.get_document("res_001") is None
    finally:
        storage.close()
