"""研究编排、战略基线卡自动失效护栏、按角色隔离注入与研究/决定路由集成单测（100% 离线）。"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_persona_layers import _request as build_persona_prompt_request

from prophex_gateway.models.prompting import (
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PopValidationResult,
    PromptBuildRequest,
)
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, ReportSummary
from prophex_gateway.models.research import (
    MacroMetricReading,
    MacroRegimeSnapshot,
    ResearchDocument,
    ResearchRunRequest,
    StrategicAnchorCard,
    StrategicAnchorUpdateRequest,
    StrategicZoneBand,
)
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.models.technical import DerivativeMarketContext
from prophex_gateway.services.infra.provider_registry_service import CompletionResult
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.research_service import ResearchService
from prophex_gateway.services.research.strategic_anchor_service import (
    StrategicAnchorService,
    evaluate_anchor_guardrail,
)
from prophex_gateway.services.research_facts.research_facts_service import ResearchFactsService


def test_strategic_anchor_guardrail_trips_on_price_macro_and_expiry(tmp_path: Path) -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    storage = SQLiteStorage(tmp_path / "gw.db")
    storage.initialize()
    repo = ResearchRepository(storage)
    try:
        repo.save_document(
            ResearchDocument(
                research_id="res_1",
                lens="macro_regime",
                symbol="BTCUSDT",
                title="BTC 宏观研究",
                question="宏观体制如何？",
                created_at=now,
                updated_at=now,
            )
        )
        anchor = StrategicAnchorCard(
            anchor_id="anc_1",
            research_id="res_1",
            symbol="BTCUSDT",
            title="BTC 多头波段基线",
            regime_label="crypto_independent",
            strategic_bias="bullish",
            thesis="回踩 62000 承接，破 59000 证伪。",
            invalidation_price="59000",
            invalidation_direction="below",
            invalidation_macro_rule="VIX >= 25",
            expires_at=now + timedelta(days=7),
            is_active=True,
            guardrail_status="active",
            updated_at=now,
        )
        repo.save_anchor(anchor, deactivate_peers=True)

        # 1. 价格未破、宏观未破、未过期 -> active
        status, reason = evaluate_anchor_guardrail(anchor, live_price="63000", macro=None, now=now)
        assert status == "active" and reason is None

        # 2. 跌破证伪价 -> price_invalidated 且落库自动停用
        price_box = ["58500"]

        class _FakeMarket:
            def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
                return {"price": price_box[0]}

        svc = StrategicAnchorService(repo, market_reader=_FakeMarket(), now_fn=lambda: now)
        effective, tripped = svc.get_effective_anchor("BTCUSDT")
        assert effective is None
        assert tripped is not None
        assert tripped.guardrail_status == "price_invalidated"
        assert tripped.is_active is False
        reloaded = repo.get_anchor("anc_1")
        assert reloaded is not None and reloaded.is_active is False

        # 3. 宏观红线检验：VIX = 27.5 >= 25 与扩展别名 TIPS <= 2.0 / FED_NET_LIQ <= 5.5 -> macro_invalidated + 中英文双语原因
        macro_stress = MacroRegimeSnapshot(
            as_of=now,
            regime="cross_asset_drain",
            pressure="credit_stress",
            metrics=[
                MacroMetricReading(
                    series_id="VIXCLS", label="波动率 VIX", source="fred", value="27.5"
                ),
                MacroMetricReading(
                    series_id="DFII10", label="美债 10Y 实际利率", source="fred", value="1.85"
                ),
                MacroMetricReading(
                    series_id="FED_NET_LIQ", label="美联储净流动性", source="fred", value="5.400"
                ),
            ],
        )
        status_m, reason_m = evaluate_anchor_guardrail(
            anchor, live_price="63000", macro=macro_stress, now=now, language="zh-CN"
        )
        assert status_m == "macro_invalidated"
        assert reason_m is not None and "触发宏观红线" in reason_m and "VIXCLS" in reason_m

        tips_anchor = anchor.model_copy(update={"invalidation_macro_rule": "10Y TIPS <= 2.0%"})
        status_tips, reason_tips = evaluate_anchor_guardrail(
            tips_anchor, live_price="63000", macro=macro_stress, now=now, language="zh-CN"
        )
        assert status_tips == "macro_invalidated"
        assert reason_tips is not None and "DFII10" in reason_tips

        liq_anchor = anchor.model_copy(update={"invalidation_macro_rule": "FED_NET_LIQ <= 5.5"})
        status_liq, reason_liq = evaluate_anchor_guardrail(
            liq_anchor, live_price="63000", macro=macro_stress, now=now, language="en-US"
        )
        assert status_liq == "macro_invalidated"
        assert reason_liq is not None and "Macro rule breached: FED_NET_LIQ" in reason_liq

        # 4. 超期检验 -> expired
        status_e, reason_e = evaluate_anchor_guardrail(
            anchor, live_price="63000", macro=None, now=now + timedelta(days=8), language="zh-CN"
        )
        assert status_e == "expired"
        assert reason_e is not None and "到期" in reason_e
    finally:
        storage.close()


def test_role_isolated_strategic_injection_blocks_bias_leakage_to_technical_sentiment_and_debate() -> (
    None
):
    builder = PromptBuilderService()
    anchor = StrategicAnchorCard(
        anchor_id="anc_iso",
        research_id="res_iso",
        symbol="BTCUSDT",
        title="独有战略标题XYZ",
        regime_label="macro_tailwind_regime",
        strategic_bias="bullish",
        thesis="秘密方向偏置论断_ONLY_FOR_JUDGE",
        key_zones=[
            StrategicZoneBand(
                role="support", label="宏观核心支撑带", price_low="60000", price_high="61500"
            )
        ],
        upcoming_risk_events=["FOMC 利率决议"],
        invalidation_price="58000",
        invalidation_direction="below",
        is_active=True,
        guardrail_status="active",
        updated_at=datetime(2026, 6, 1, tzinfo=UTC),
    )

    for neutral_role in ("Technical", "Sentiment"):
        req: PromptBuildRequest = build_persona_prompt_request(neutral_role).model_copy(
            update={"strategic_anchor": anchor}
        )
        res = builder.build(req)
        assert "=== 战略结构边界（无方向偏置） ===" not in res.full_prompt
        assert "=== 生效中的战略基线卡 ===" not in res.full_prompt
        assert "独有战略标题XYZ" not in res.full_prompt
        assert "秘密方向偏置论断_ONLY_FOR_JUDGE" not in res.full_prompt

    for debate_role in ("Long", "Short"):
        req = build_persona_prompt_request(debate_role).model_copy(
            update={"strategic_anchor": anchor}
        )
        res = builder.build(req)
        assert "=== 战略结构边界（无方向偏置） ===" in res.full_prompt
        assert "=== 生效中的战略基线卡 ===" not in res.full_prompt
        assert "宏观核心支撑带" in res.full_prompt
        assert "FOMC 利率决议" in res.full_prompt
        # 严格禁止向多空辩手泄露方向偏置与 thesis
        assert "秘密方向偏置论断_ONLY_FOR_JUDGE" not in res.full_prompt
        assert '"strategic_bias"' not in res.full_prompt

    for ruling_role in ("Judge", "FinalReporter", "Evaluator"):
        req = build_persona_prompt_request(ruling_role).model_copy(
            update={"strategic_anchor": anchor}
        )
        res = builder.build(req)
        assert "=== 生效中的战略基线卡 ===" in res.full_prompt
        assert "秘密方向偏置论断_ONLY_FOR_JUDGE" in res.full_prompt
        assert '"strategic_bias":"bullish"' in res.full_prompt


def test_report_assembler_computes_strategic_tension_on_conflict_and_invalidation() -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    anchor = StrategicAnchorCard(
        anchor_id="anc_1",
        research_id="res_1",
        symbol="BTCUSDT",
        title="大周期偏多",
        regime_label="crypto_independent",
        strategic_bias="bullish",
        thesis="看多",
        is_active=True,
        guardrail_status="active",
        updated_at=now,
    )
    prompt_res = PromptBuilderService().build(build_persona_prompt_request("FinalReporter"))
    final_exec = PersonaExecutionResult(
        persona="FinalReporter",
        prompt=prompt_res,
        validation=PopValidationResult(
            pop=PersonaPop(
                persona="FinalReporter",
                analysis=PersonaPopAnalysis(direction="short", confidence=0.72),
                generated_at=now,
            )
        ),
        normalized_payload={"report_summary_thesis": "战术偏空"},
    )
    assembler = ReportAssemblerService()
    report_conflict = assembler.assemble(
        task_id="t_1",
        symbol="BTCUSDT",
        persona_results=[final_exec],
        status="completed",
        strategic_anchor=anchor,
    )
    assert report_conflict.strategic_anchor_id == "anc_1"
    assert report_conflict.strategic_tension is not None
    assert "冲突" in report_conflict.strategic_tension
    assert "偏多" in report_conflict.strategic_tension
    assert "偏空" in report_conflict.strategic_tension
    assert "bullish" not in report_conflict.strategic_tension
    assert "short" not in report_conflict.strategic_tension

    report_tripped = assembler.assemble(
        task_id="t_2",
        symbol="BTCUSDT",
        persona_results=[final_exec],
        status="completed",
        strategic_anchor=None,
        strategic_anchor_invalidated_reason="Live price breached 59000",
    )
    assert report_tripped.strategic_anchor_id is None
    assert report_tripped.strategic_tension is not None
    assert "自动停用" in report_tripped.strategic_tension


def test_research_service_execute_bilingual_stages_and_clean_cards(tmp_path: Path) -> None:
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    storage = SQLiteStorage(tmp_path / "gw.db")
    storage.initialize()
    repo = ResearchRepository(storage)

    class _FakeKlineStore:
        def read_window(
            self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
        ) -> list[dict[str, object]]:
            return [
                {
                    "ts": (now - timedelta(days=30 - i)).isoformat(),
                    "open": "64000",
                    "high": "65000",
                    "low": "63000",
                    "close": "64500",
                    "volume": "200",
                    "quote_volume": "12900000",
                    "taker_buy_base_volume": "130",
                    "taker_buy_quote_volume": "8385000",
                }
                for i in range(30)
            ]

        def ensure_range(
            self,
            symbol: str,
            timeframe: str,
            start_epoch: int,
            end_epoch: int,
            *,
            max_pages: int | None = None,
            should_stop: Callable[[], bool] | None = None,
            on_page: Callable[[int], None] | None = None,
        ) -> bool:
            return True

    class _FakeMarket:
        def live_symbol_ticker(self, symbol: str) -> dict[str, str]:
            return {"price": "65000"}

        def cached_derivatives_context(self, symbol: str) -> DerivativeMarketContext | None:
            return None

    class _FakeReports:
        def get(self, report_id: str) -> AnalysisReport:
            raise KeyError(report_id)

        def list(
            self, *, symbol: str | None = None, limit: int = 50, offset: int = 0
        ) -> list[AnalysisReport]:
            return []

    class _FakeOutcomes:
        def evaluate(self, report: AnalysisReport) -> ReportPlanOutcome:
            return ReportPlanOutcome(
                report_id=report.report_id,
                symbol=report.symbol,
                timeframe="4h",
                status="entered_open",
            )

    class _FakeLlm:
        def __init__(self) -> None:
            self.calls = 0

        def invoke_completion(
            self,
            model: DeepSeekModelSettings,
            *,
            prompt: str,
            language: str = "en-US",
            timeout_seconds: float | None = None,
            cancel_check: object = None,
        ) -> CompletionResult:
            self.calls += 1
            if self.calls == 1:
                body = {
                    "title": "BTC 筹码与历史基率深潜",
                    "executive_summary": "POC 位于 64000，美盘主导买盘。",
                    "sections": [
                        {
                            "heading": "一、筹码分布",
                            "body": "64000 为核心密集区。",
                            "cited_card_ids": ["ev_volume_profile"],
                        }
                    ],
                    "comparison_table": [
                        {"subject": "BTC", "stage": "承接", "key_levels": "64000", "stance": "偏多"}
                    ],
                    "counter_evidence": ["若跌破 61000 则结构转弱"],
                    "next_branches": [
                        {
                            "label": "拆解期权墙",
                            "rationale": "看 60000 Put 墙",
                            "suggested_prompt": "检查 Deribit 期权墙",
                            "suggested_operators": ["option_wall"],
                        }
                    ],
                    "anchor": {
                        "title": "BTC 战略基线",
                        "regime_label": "crypto_independent",
                        "strategic_bias": "bullish",
                        "thesis": "回踩 64000 承接",
                        "invalidation_price": "61000",
                        "invalidation_direction": "below",
                        "valid_days": 14,
                    },
                }
            else:
                body = {
                    "finding_summary": "Deribit 期权墙在 60000 堆积明显买盘防线。",
                    "next_branches": [],
                }
            return CompletionResult(content=json.dumps(body, ensure_ascii=False))

    try:
        facts = ResearchFactsService(
            kline_store=_FakeKlineStore(),
            market_service=_FakeMarket(),
            report_service=_FakeReports(),
            outcome_service=_FakeOutcomes(),
            decision_reader=repo,
            now_fn=lambda: now,
        )
        anchors = StrategicAnchorService(repo, market_reader=_FakeMarket(), now_fn=lambda: now)
        cockpit = ResearchCockpitService(facts, anchors, now_fn=lambda: now)
        model_cfg = DeepSeekModelSettings(api_key=SecretStr("sk-test-offline"))
        svc = ResearchService(
            repository=repo,
            cockpit=cockpit,
            llm_invoker=_FakeLlm(),
            model_resolver=lambda: model_cfg,
            now_fn=lambda: now,
        )
        stages: list[tuple[str, str]] = []
        doc = svc.execute_sync(
            ResearchRunRequest(
                lens="structure_base_rate", symbol="BTCUSDT", output_language="zh-CN"
            ),
            on_stage=lambda st, det: stages.append((st, det)),
        )
        assert doc.title == "BTC 筹码与历史基率深潜"
        assert doc.web_enabled is True
        assert len(doc.sections) == 1
        # 剥离模型输出的冗余中文序号前缀（一、），避免 UI 左侧 01 标号叠号
        assert doc.sections[0].heading == "筹码分布"
        assert doc.anchor is not None and doc.anchor.invalidation_price == "61000"
        assert any("确定性" in det for _st, det in stages)
        assert all("Synthesizing" not in det and "Computing" not in det for _st, det in stages)

        # 中文物证卡显式含日线收盘与筹码参考现价（千分位格式），零代码枚举泄漏
        vp_card = next(c for c in doc.evidence_cards if c.card_id == "ev_volume_profile")
        assert any("日线末根收盘：64,500" in fact and "65,000" in fact for fact in vp_card.facts)
        joined_cards = "\n".join(
            [
                c.summary + "\n" + "\n".join(c.facts) + "\n" + c.source_label
                for c in doc.evidence_cards
            ]
        )
        for leaked in (
            "net_base",
            "buy_ratio",
            "region_restricted",
            "http_451",
            "insufficient_history",
        ):
            assert leaked not in joined_cards
    finally:
        storage.close()


def test_research_and_report_decision_http_endpoints(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    runtime = cast(FastAPI, client.app).state.runtime
    # 1. 保存一份报告并验证 PUT / GET / DELETE decision 不改写不可变报告主体
    report = AnalysisReport(
        report_id="rpt_dec_test",
        task_id="task_dec_test",
        symbol="BTCUSDT",
        status="completed",
        summary=ReportSummary(direction="long", confidence="75%", thesis="原始不可变论点"),
    )
    runtime.report_service.save(report)

    put_resp = client.put(
        "/api/v1/reports/rpt_dec_test/decision",
        headers=auth_headers,
        json={"status": "adopted", "note": "已挂单介入"},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["data"]["status"] == "adopted"

    get_resp = client.get("/api/v1/reports/rpt_dec_test", headers=auth_headers)
    assert get_resp.status_code == 200
    data = get_resp.json()["data"]
    assert data["summary"]["thesis"] == "原始不可变论点"
    assert data["user_decision"]["status"] == "adopted"
    assert data["user_decision"]["note"] == "已挂单介入"

    list_resp = client.get("/api/v1/reports", headers=auth_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["items"][0]["user_decision_status"] == "adopted"

    del_resp = client.delete("/api/v1/reports/rpt_dec_test/decision", headers=auth_headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["data"]["deleted"] is True

    # 2. 0-Token 研究态势舱（离线 0 外网请求，且跳过无用的 40 份战术报告复盘扫描）
    cockpit_resp = client.get("/api/v1/research/cockpit?symbol=BTCUSDT", headers=auth_headers)
    assert cockpit_resp.status_code == 200
    cockpit = cockpit_resp.json()["data"]
    assert cockpit["symbol"] == "BTCUSDT"
    assert "macro" in cockpit and "volume_profile" in cockpit
    assert cockpit["report_review"] is None
    assert "tripped_anchor_notice" in cockpit

    # 3. 研究文档与战略基线卡接口（含激活与删除）
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    anchor = StrategicAnchorCard(
        anchor_id="anc_http_1",
        research_id="res_http_1",
        symbol="BTCUSDT",
        title="HTTP 测试基线",
        regime_label="crypto_independent",
        strategic_bias="bullish",
        thesis="回踩承接",
        is_active=False,
        guardrail_status="inactive",
        updated_at=now,
    )
    runtime.research_repository.save_document(
        ResearchDocument(
            research_id="res_http_1",
            lens="structure_base_rate",
            symbol="BTCUSDT",
            title="HTTP 研究备忘录",
            question="BTC 筹码分布？",
            anchor=anchor,
            created_at=now,
            updated_at=now,
        )
    )
    runtime.research_repository.save_anchor(anchor)

    docs_resp = client.get("/api/v1/research/documents", headers=auth_headers)
    assert docs_resp.status_code == 200
    assert docs_resp.json()["total"] == 1

    upd_anchor = client.put(
        "/api/v1/research/anchors/anc_http_1",
        headers=auth_headers,
        json=StrategicAnchorUpdateRequest(is_active=True, title="已激活基线").model_dump(
            exclude_none=True
        ),
    )
    assert upd_anchor.status_code == 200
    assert upd_anchor.json()["data"]["is_active"] is True
    assert upd_anchor.json()["data"]["title"] == "已激活基线"

    active_resp = client.get("/api/v1/research/anchors/active?symbol=BTCUSDT", headers=auth_headers)
    assert active_resp.status_code == 200
    assert len(active_resp.json()["items"]) == 1

    del_doc = client.delete("/api/v1/research/documents/res_http_1", headers=auth_headers)
    assert del_doc.status_code == 200
    assert del_doc.json()["data"]["deleted"] is True

    # 4. 外部 SOTA 双向协作桥：事实包自动落盘（零密钥）+ 严格校验导回并激活全局战略基线
    bundle_resp = client.get("/api/v1/research/context-bundle", headers=auth_headers)
    assert bundle_resp.status_code == 200
    bundle = bundle_resp.json()["data"]
    assert bundle["scope"] == "global"
    assert bundle["benchmark_symbol"] == "BTCUSDT"
    snapshot_dir = Path(bundle["snapshot_dir"])
    md_file = snapshot_dir / "latest-strategic-context.md"
    json_file = snapshot_dir / "latest-strategic-context.json"
    guide_file = snapshot_dir / "AGENT-GUIDE.txt"
    assert md_file.is_file() and json_file.is_file() and guide_file.is_file()
    md_text = md_file.read_text(encoding="utf-8")
    assert runtime.settings.token not in md_text
    assert "Prophex" in md_text

    imp_resp = client.post(
        "/api/v1/research/import",
        headers=auth_headers,
        json={
            "title": "外部 SOTA 全市场战略研报",
            "source_model": "Antigravity SOTA",
            "symbol": None,
            "lens": "panoramic_macro",
            "output_language": "zh-CN",
            "activate_anchor": True,
            "executive_summary": "当前全市场偏谨慎防御，等待二探确认。",
            "sections": [
                {
                    "heading": "一、宏观水龙头",
                    "body": "净流动性走平，耐心等待验证。",
                    "cited_card_ids": ["ev_macro_regime"],
                }
            ],
            "counter_evidence": ["若放量收复 POC 则偏防守立论失效"],
            "anchor": {
                "title": "全市场 · 外部 SOTA 战略基线",
                "regime_label": "macro_defensive",
                "strategic_bias": "neutral",
                "thesis": "严禁中轴追高",
                "invalidation_summary": "放量站稳核心筹码峰即失效",
                "expires_days": 14,
            },
        },
    )
    assert imp_resp.status_code == 200
    imp_doc = imp_resp.json()["data"]
    assert imp_doc["symbol"] is None
    assert imp_doc["anchor"]["is_active"] is True
    assert imp_doc["provenance"][0]["source_kind"] == "external_sota"
    assert "Antigravity SOTA" in imp_doc["provenance"][0]["label"]


def test_research_cli_offline_export_and_import_roundtrip(tmp_path: Path) -> None:
    import json as _json

    from prophex_gateway.research_cli import main as research_cli_main

    state_dir = tmp_path / "portable-data"
    assert research_cli_main(["export", "--state-dir", str(state_dir)]) == 0
    ctx_dir = state_dir / "research-context"
    assert (ctx_dir / "latest-strategic-context.md").is_file()
    assert (ctx_dir / "latest-strategic-context.json").is_file()
    assert (ctx_dir / "AGENT-GUIDE.txt").is_file()

    memo_file = tmp_path / "sota_memo.json"
    memo_file.write_text(
        _json.dumps(
            {
                "title": "CLI 导入的外部 SOTA 战略简报",
                "source_model": "Gemini Pro",
                "executive_summary": "全市场中期观望，等待净流动性拐点。",
                "sections": [{"heading": "宏观总览", "body": "外部模型综合结论。"}],
                "anchor": {
                    "title": "CLI 全局基线",
                    "strategic_bias": "neutral",
                    "thesis": "等待流动性改善",
                    "invalidation_summary": "突破上沿证伪",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert (
        research_cli_main(
            ["import", "--state-dir", str(state_dir), "--file", str(memo_file), "--activate"]
        )
        == 0
    )


def test_research_emphasis_budget_enforcement_and_prompt_contract() -> None:
    from prophex_gateway.models.research import ResearchComparisonRow, ResearchSection
    from prophex_gateway.services.research.research_prompts import (
        build_synthesis_prompt,
        enforce_research_document_emphasis,
    )

    zh_prompt = build_synthesis_prompt(
        lens="panoramic_macro",
        symbol=None,
        question="全局战略研判",
        evidence_cards=[],
        web_snippets=[],
        language="zh-CN",
    )
    assert "++…++" in zh_prompt and "--…--" in zh_prompt and "!!…!!" in zh_prompt
    assert "TIPS <= 2.0" in zh_prompt and "FED_NET_LIQ" in zh_prompt

    title, summary, sections, rows, counter = enforce_research_document_emphasis(
        title="**禁止标题加粗**与++绿标++",
        executive_summary="**一** **二** **三** ++多1++ ++多2++ --空1-- !!警1!!",
        sections=[
            ResearchSection(
                section_id="s1",
                heading="!!章名去标!!",
                body="**章1** **章2** **章3** ++多3++ ++多4++ ++多5++",
            )
        ],
        comparison_table=[
            ResearchComparisonRow(
                subject="**BTC**",
                stage="--下跌--",
                key_levels="!!60000!!",
                stance="++低吸++ --追空-- !!严防插针!!",
            )
        ],
        counter_evidence=["!!警2!! !!警3!! !!警4!! !!警5!!"],
    )
    assert title == "禁止标题加粗与绿标"
    # 摘要最多 2 处加粗：第 3 处剥语法留内文
    assert (
        "**一**" in summary and "**二**" in summary and "**三**" not in summary and "三" in summary
    )
    assert sections[0].heading == "章名去标"
    # 多头绿标全文上限 4 处：摘要 2 + 章节前 2 保留，第 5 处剥语法
    assert (
        "++多4++" in sections[0].body
        and "++多5++" not in sections[0].body
        and "多5" in sections[0].body
    )
    assert rows[0].subject == "BTC" and rows[0].stage == "下跌" and rows[0].key_levels == "60000"
    # 表格 stance 多头已满 4 处被剥除，空头与第 2 处警示保留；counter 中第 3/4 处警示保留，第 5 处起剥语法
    assert "++低吸++" not in rows[0].stance and "低吸" in rows[0].stance
    assert "--追空--" in rows[0].stance and "!!严防插针!!" in rows[0].stance
    assert (
        "!!警2!!" in counter[0]
        and "!!警3!!" in counter[0]
        and "!!警4!!" not in counter[0]
        and "警4" in counter[0]
    )


def test_clean_heading_and_web_search_hygiene_filters() -> None:
    from prophex_gateway.services.research.research_prompts import clean_section_heading
    from prophex_gateway.services.research.research_web_helpers import (
        is_noisy_foreign_web_item as _is_noisy_foreign_web_item,
    )
    from prophex_gateway.services.research.research_web_helpers import (
        sanitize_web_snippet as _sanitize_web_snippet,
    )
    from prophex_gateway.services.research.research_web_helpers import (
        web_story_dedup_key as _web_story_dedup_key,
    )

    assert clean_section_heading("① 宏观水龙头与流动性") == "宏观水龙头与流动性"
    assert clean_section_heading("维度二：周期坐标") == "周期坐标"
    assert clean_section_heading("03. 期权墙与仓位") == "期权墙与仓位"
    assert clean_section_heading("二、筹码地形") == "筹码地形"

    assert _is_noisy_foreign_web_item(
        "Ціна біткоїна впала нижче 70000", "Аналіз ринку", "https://example.com/uk/btc"
    )
    assert _is_noisy_foreign_web_item(
        "Giá bitcoin hôm nay giảm mạnh", "Tin tức thị trường", "https://example.com/vi/news"
    )
    assert not _is_noisy_foreign_web_item(
        "Fed holds rates steady amid sticky inflation",
        "Treasury yields climbed after FOMC.",
        "https://www.reuters.com/markets/us/fed-holds-rates-2026-06-01/",
    )

    cleaned = _sanitize_web_snippet(
        r"BTC falls below **\$70,000** with \frac{1}{2} volume ## alert"
    )
    assert "\\frac" not in cleaned and "**" not in cleaned and "##" not in cleaned
    assert "70,000" in cleaned

    k1 = _web_story_dedup_key(
        "https://www.coindesk.com/markets/2026/06/01/bitcoin-etf-outflows-surge?utm_source=x",
        "Bitcoin ETF outflows surge",
    )
    k2 = _web_story_dedup_key(
        "https://www.coindesk.com/zh/markets/2026/06/01/bitcoin-etf-outflows-surge/",
        "Bitcoin ETF outflows surge",
    )
    assert k1 == k2
