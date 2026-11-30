"""库里那份载荷缺身份或缺状态时，不许替它编一个。

`ReportService._decode_payload` 过去给缺字段的行补 `rpt_unknown` / `task_unknown` / `UNKNOWN` /
`status="partial"`。四份都是"看着像结论"的假值：两行都缺 id 时它们共用同一个 id，于是删除其一
可能命中另一行、"有没有被引用"答的是别的报告；`UNKNOWN` 会在界面上摆成一个从没存在过的交易对；
`partial` 替用户宣布"这份报告出了部分结论"。现在缺身份的载荷**读不出来**：列表侧丢弃并留痕，
单份读取按"没有这份报告"处理，而不是把 `ValueError` 穿成一次 500。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pytest
from _report_assembly_helpers import assemble_report

from prophex_gateway.models.reports import AnalysisReport, ReportDigest, ReportReference
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.report.report_service import ReportService

_FROZEN_AT = datetime(2026, 11, 15, 8, 30, tzinfo=timezone.utc)


def _reports(tmp_path: Path) -> tuple[ReportService, SQLiteStorage]:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ReportService(storage)
    for report_id in ("rpt_broken", "rpt_intact"):
        service.save(
            AnalysisReport(
                report_id=report_id,
                task_id=f"task_{report_id.removeprefix('rpt_')}",
                symbol="BTCUSDT",
                status="completed",
            )
        )
    return service, storage


def _strip(storage: SQLiteStorage, report_id: str, payload: dict[str, object]) -> None:
    """把库里那一行换成缺字段的载荷（写路径本来存整份模型，这里模拟历史行）。"""
    with storage.write_connection() as connection:
        connection.execute(
            "UPDATE reports SET payload_json = ? WHERE report_id = ?",
            (json.dumps(payload), report_id),
        )
        connection.commit()


def test_a_row_without_identity_or_status_is_not_a_report(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service, storage = _reports(tmp_path)
    _strip(storage, "rpt_broken", {"symbol": "BTCUSDT"})

    with caplog.at_level(logging.WARNING, logger="prophex_gateway.services.report.report_service"):
        listed_items, _total = service.list(limit=20, offset=0)
        listed = [report.report_id for report in listed_items]
        with pytest.raises(KeyError):
            service.get("rpt_broken")

    assert listed == ["rpt_intact"], "缺身份的行不能带着编出来的 id 出现在列表里"
    # 少一份报告与"从没生成过那一份"在界面上同形，丢弃必须留痕。
    assert any("unreadable report payload" in record.getMessage() for record in caplog.records)


def test_a_complete_row_still_round_trips(tmp_path: Path) -> None:
    service, _storage = _reports(tmp_path)

    intact = service.get("rpt_intact")

    assert intact.report_id == "rpt_intact"
    assert intact.status == "completed"


def test_an_older_payload_without_partial_reason_still_reads(tmp_path: Path) -> None:
    """新增的「部分结果」原因字段必须带默认值：旧载荷缺它不报错、也不许替它编一个原因。"""
    service, storage = _reports(tmp_path)
    payload = json.loads(storage.get_report_payload("rpt_intact") or "{}")
    payload.pop("partial_reason", None)
    payload.pop("failed_stage", None)
    _strip(storage, "rpt_intact", payload)

    report = service.get("rpt_intact")

    assert report.status == "completed"
    assert report.partial_reason is None
    assert report.failed_stage is None


def test_an_older_payload_without_content_scope_reads_as_unknown(tmp_path: Path) -> None:
    """旧报告没有 content_scope 时读成 None（未知），不许默认成 current_only。"""
    service, storage = _reports(tmp_path)
    payload = json.loads(storage.get_report_payload("rpt_intact") or "{}")
    payload.pop("content_scope", None)
    _strip(storage, "rpt_intact", payload)

    report = service.get("rpt_intact")

    assert report.content_scope is None


def test_an_older_payload_without_the_frozen_live_price_reads(tmp_path: Path) -> None:
    """旧报告没有冻结现价两格时照旧读得出来，且两格是 None——不编一个价。"""
    service, storage = _reports(tmp_path)
    payload = json.loads(storage.get_report_payload("rpt_intact") or "{}")
    payload.pop("live_price", None)
    payload.pop("live_price_at", None)
    _strip(storage, "rpt_intact", payload)

    report = service.get("rpt_intact")

    assert report.live_price is None
    assert report.live_price_at is None


def test_assembly_stamps_the_frozen_live_price_onto_the_report() -> None:
    """装配层把快照冻结的现价连时刻盖到报告上；快照没给就是 None。"""
    report = assemble_report({}, live_price="110.5", live_price_at=_FROZEN_AT)

    assert report.live_price == "110.5"
    assert report.live_price_at == _FROZEN_AT
    assert assemble_report({}).live_price is None


def test_the_retired_digest_summary_slots_stay_retired() -> None:
    """退役的四个 digest 死字段不得复活（防复制旧声明加回来）。

    它们契约从未列过、前后端零消费者，Evaluator 每次都在为它们的 null 记 info——
    退役随 清库执行。哪天要恢复"摘要"语义，走新决策而不是把这几个名字加回来。
    """
    retired = {
        "sentiment_state_summary",
        "sentiment_evidence_summary",
        "data_sources_summary",
        "debug_summary",
    }
    assert not (retired & set(ReportDigest.model_fields)), "退役字段又回到了模型上"


def test_the_list_item_carries_whether_it_continues_another_report(tmp_path: Path) -> None:
    """列表要能说出"这份接的是哪一份"：有引用给 id，没有给 `None`——不许编一个。"""
    service, _storage = _reports(tmp_path)
    service.save(
        AnalysisReport(
            report_id="rpt_continuation",
            task_id="task_continuation",
            symbol="BTCUSDT",
            status="completed",
            reference=ReportReference(
                report_id="rpt_intact",
                comparison_summary="相比上一次：方向一致。",
            ),
        )
    )

    items = {item.report_id: item for item in service.list()[0]}

    assert items["rpt_continuation"].reference_report_id == "rpt_intact"
    assert items["rpt_intact"].reference_report_id is None
