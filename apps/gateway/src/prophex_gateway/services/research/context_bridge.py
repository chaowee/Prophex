"""外部 SOTA 模型/Agent 双向协作桥：零密钥确定性快照落盘与外部研报/战略基线校验导入。"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from prophex_gateway.localization import localize
from prophex_gateway.models.research import (
    ResearchCockpitResponse,
    ResearchDocument,
    ResearchProvenanceEntry,
    ResearchSection,
    StrategicAnchorCard,
    StrategicAnchorUpdateRequest,
)
from prophex_gateway.models.research_bridge import (
    ResearchContextBundleResponse,
    ResearchImportRequest,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.prompt_builder.pop_normalizer import strip_emphasis_marks
from prophex_gateway.services.research.cockpit_service import ResearchCockpitService
from prophex_gateway.services.research.research_prompts import (
    clean_section_heading,
    enforce_research_document_emphasis,
)
from prophex_gateway.services.research.strategic_anchor_service import StrategicAnchorService

_IMPORT_SCHEMA_EXAMPLE = """{
  "title": "BTC 与宏观流动性 4 周战略研报",
  "source_model": "External SOTA",
  "symbol": null,
  "lens": "panoramic_macro",
  "output_language": "zh-CN",
  "activate_anchor": false,
  "executive_summary": "2-4 句核心战略定调，所有关键数字必须锚定本事实包。",
  "sections": [
    {
      "heading": "一、宏观水龙头与跨资产体制",
      "body": "基于美联储净流动性、实际利率与跨资产相关性的因果研判……",
      "cited_card_ids": ["ev_macro_regime"]
    }
  ],
  "comparison_table": [
    {
      "subject": "BTC",
      "stage": "长周期筹码承接测试",
      "key_levels": "POC 63363 / 支撑 48000",
      "stance": "等二探确认，严禁追高"
    }
  ],
  "counter_evidence": ["若美债实际利率跌破 1.6% 且放量收复 POC，则谨慎立场证伪"],
  "anchor": {
    "title": "全市场 · 宏观防御与二探观察基线",
    "regime_label": "macro_defensive",
    "strategic_bias": "neutral",
    "thesis": "供战术层 Judge 对照的一句话战略核心判断。",
    "key_zones": [
      {"role": "resistance", "label": "长周期核心筹码峰", "price_low": "62500", "price_high": "64500"},
      {"role": "support", "label": "下方战略承接带", "price_low": "47000", "price_high": "49500"}
    ],
    "upcoming_risk_events": ["FOMC 利率决议"],
    "invalidation_price": "66000",
    "invalidation_direction": "above",
    "invalidation_macro_rule": "OAS >= 5.0",
    "invalidation_summary": "日线站稳 66000 或高收益信用利差突破 5.0% 时本基线自动失效。",
    "expires_days": 14
  }
}"""

_AGENT_GUIDE_TEXT = """Prophex Strategic Research Context Bridge (Zero-Secret Snapshot)
================================================================

Files in this directory are automatically refreshed by Prophex (both source dev
and portable Windows editions) whenever the Research cockpit or macro cache updates.
They NEVER contain API keys or local authentication tokens.

1. Read deterministic market & macro facts (no running gateway required):
   - latest-strategic-context.md   : Human & SOTA LLM friendly briefing + import JSON template
   - latest-strategic-context.json : Full structured JSON (FRED Net Liquidity/TIPS/OAS/T10Y2Y,
     Yahoo Finance cross-asset correlations, BTC cycle/MA200/volume profile/LVN, UTC session taker flow,
     historical analog base rates, Deribit option walls, ephemeral market breadth, active anchor)

2. Write a finished SOTA Strategic Memo + Strategic Anchor back into Prophex:
   Option A (UI): Open Prophex -> Research -> "External AI" -> "Import Memo / Anchor" and paste JSON.
   Option B (Local HTTP API when Prophex is running):
     - Discover live host/port from ../discovery.json and local token from ../.token
     - POST http://<host>:<port>/api/v1/research/import with header X-Prophex-Token: <token>
   Option C (Built-in CLI, works in source dev and portable app/python/python.exe):
     - python -m prophex_gateway.research_cli export --state-dir "<state_dir>"
     - python -m prophex_gateway.research_cli import --state-dir "<state_dir>" --file memo.json
"""


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _macro_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = [
        "",
        "## 1. Macro Liquidity & Cross-Asset Regime (FRED + Yahoo Finance)",
        "",
    ]
    if cockpit.macro.metrics:
        for m in cockpit.macro.metrics:
            pct = f" (252D P{m.percentile_252d})" if m.percentile_252d is not None else ""
            chg = f" | 20D/4W chg: {m.change_20d}" if m.change_20d else ""
            lines.append(
                f"- **{m.label}** (`{m.series_id}`): `{m.value or '--'} {m.unit or ''}`{chg}{pct} [{m.latest_date or '-'}]"
            )
    else:
        lines.append("- No cached FRED macro series yet.")

    if cockpit.macro.correlations:
        lines.append("")
        lines.append("### Cross-Asset Correlations vs BTC")
        for c in cockpit.macro.correlations:
            lines.append(
                f"- {c.label} (`{c.asset_id}`): 20D={c.corr_recent_20d} | 120D={c.corr_baseline_120d} | shift={c.shift} | 252D DD={c.drawdown_from_high_pct}%"
            )
    return lines


def _cycle_volume_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = ["", f"## 2. Cycle Position & Long-Range Volume Profile ({cockpit.symbol})", ""]
    cp = cockpit.cycle_position
    if cp is not None and cp.close is not None:
        lines.append(
            f"- Close: `{cp.close}` | MA200: `{cp.ma200}` ({cp.ma200_deviation_pct:+.2f}%)"
            if cp.ma200_deviation_pct is not None
            else f"- Close: `{cp.close}` | Bars covered: {cp.bars_covered}"
        )
        lines.append(
            f"- 365D Drawdown: `{cp.drawdown_from_high_pct}%` | RV20D: `{cp.realized_vol_20d_pct}%` | RV90D: `{cp.realized_vol_90d_pct}%`"
        )
    vp = cockpit.volume_profile
    if vp.status == "ok":
        lines.append(
            f"- {vp.lookback_days}D Volume Profile ({vp.timeframe}, {vp.bars_scanned} bars): "
            f"Spot `{vp.current_price}` | POC `{vp.poc_price}` | 70% VA `{vp.val_price} – {vp.vah_price}` | In LVN: `{vp.current_in_lvn}`"
        )
        for band in vp.hvn_bands[:3]:
            lines.append(
                f"  - HVN: `{band.price_low} – {band.price_high}` ({band.volume_share_pct}%)"
            )
        for band in vp.lvn_bands[:3]:
            lines.append(
                f"  - LVN Vacuum: `{band.price_low} – {band.price_high}` ({band.volume_share_pct}%)"
            )
    else:
        lines.append(f"- Volume Profile unavailable (`{vp.status}`, bars={vp.bars_scanned}).")
    return lines


def _session_flow_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = ["", f"## 3. Global UTC Session Taker Flow ({cockpit.symbol})", ""]
    sf = cockpit.session_flow
    if sf.status == "ok":
        lines.append(
            f"- Dominant: `{sf.dominant_session}` (`{sf.dominant_side}`), coverage `{sf.taker_coverage_pct}%`"
        )
        for row in sf.sessions:
            ratio = f"{row.buy_ratio * 100:.1f}%" if row.buy_ratio is not None else "--"
            lines.append(
                f"  - {row.label} ({row.utc_hours}): net_quote=`{row.net_quote:+.0f}` | buy_ratio=`{ratio}`"
            )
    else:
        lines.append(f"- Session flow unavailable (`{sf.status}`).")
    return lines


def _analogs_and_options_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = ["", "## 4. Historical Cycle Analogs & Deribit Option Walls", ""]
    an = cockpit.historical_analogs
    lines.append(f"- Preset `{an.preset}`: {an.rule_description}")
    if an.status == "ok":
        win30 = f"{an.win_rate_30d_pct}%" if an.win_rate_30d_pct is not None else "--"
        med30 = (
            f"{an.median_return_30d_pct:+.1f}%" if an.median_return_30d_pct is not None else "--"
        )
        win90 = f"{an.win_rate_90d_pct}%" if an.win_rate_90d_pct is not None else "--"
        med90 = (
            f"{an.median_return_90d_pct:+.1f}%" if an.median_return_90d_pct is not None else "--"
        )
        retest30 = f"{an.retest_rate_30d_pct}%" if an.retest_rate_30d_pct is not None else "--"
        lines.append(
            f"  - Samples: `{an.sample_count}` ({an.history_days_covered}d) | "
            f"30D win `{win30}` (med `{med30}`) | "
            f"90D win `{win90}` (med `{med90}`) | "
            f"30D retest `{retest30}`"
        )
        if an.failed_sample_dates:
            lines.append(f"  - Failed 90D Dates: {', '.join(an.failed_sample_dates)}")
    else:
        lines.append(
            f"  - Gate not met: `{an.status}` (days={an.history_days_covered}, samples={an.sample_count})"
        )

    opt = cockpit.option_wall
    if opt.status in {"ok", "cached"}:
        lines.append(
            f"- Deribit {opt.currency} ({opt.status}): Call OI `{opt.total_call_oi:.0f}` | Put OI `{opt.total_put_oi:.0f}` | P/C `{opt.put_call_ratio}` | Avg IV `{opt.avg_mark_iv}%`"
        )
        if opt.top_call_strikes:
            lines.append(
                "  - Top Call Walls: "
                + ", ".join(f"{w.strike:g} ({w.call_oi:.0f})" for w in opt.top_call_strikes[:3])
            )
        if opt.top_put_strikes:
            lines.append(
                "  - Top Put Walls: "
                + ", ".join(f"{w.strike:g} ({w.put_oi:.0f})" for w in opt.top_put_strikes[:3])
            )
    else:
        lines.append(f"- Deribit Option Wall: `{opt.status}` ({opt.error_detail or 'not synced'})")
    return lines


def _breadth_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = ["", "## 5. Ephemeral Market-Wide Breadth & Rotation", ""]
    br = cockpit.market_breadth
    if br.status == "ok" and br.universe_size > 0:
        lines.append(
            f"- Top {br.universe_size}: advancing `{br.advancing_pct}%` | median 24h `{br.median_change_24h_pct}%` | BTC vol share `{br.btc_volume_share_pct}%` | {br.regime_note or ''}"
        )
        for cand in br.candidates[:10]:
            lines.append(
                f"  - `{cand.symbol}` [{cand.tag}]: 24h={cand.change_24h_pct:+.1f}% | RS7D={cand.rs_7d_vs_btc_pct} | RVOL={cand.rvol_20d} | flow={cand.spot_perp_state or '-'}"
            )
    else:
        lines.append(
            f"- Breadth: `{br.status}` ({br.error_detail or 'not scanned yet; ephemeral scan leaves zero disk files'})"
        )
    return lines


def _health_section_lines(cockpit: ResearchCockpitResponse) -> list[str]:
    lines = ["", "## 6. Data Source Health & Active Anchor", ""]
    for src in cockpit.macro.sources:
        lines.append(
            f"- `{src.source}`: `{src.health}` (latest={src.latest_data_date or '-'}, detail={src.last_error_detail or 'ok'})"
        )
    if cockpit.active_anchor is not None:
        anc = cockpit.active_anchor
        lines.append(
            f"- Active Strategic Anchor: **{anc.title}** (`{anc.symbol or 'global'}` / `{anc.strategic_bias}` / invalidation `{anc.invalidation_price or '-'}`)"
        )
    return lines


def _import_instructions_lines() -> list[str]:
    return [
        "",
        "## 7. Instructions for External SOTA Model (Importable JSON Output)",
        "",
        "Synthesize ONLY from the verified numbers above (plus web search if available; clearly flag divergences).",
        "Do not fabricate unprovided numbers. For inline emphasis in executive_summary, section bodies, "
        "counter_evidence, and comparison_table stance, you may use only four closed markers: "
        "`**…**` neutral strong (<= 10 overall, <= 2/section), `++…++` bullish, `--…--` bearish, `!!…!!` warning "
        "(<= 4 each; never nested; no HTML; use `—` for dashes; keep titles/headings/key_levels plain). "
        "Omit leading numbers from section headings, split each section body into 2–4 concise newline-separated bullets, "
        "format prices with commas (<= 2 decimals), and keep anchor.regime_label concise (4–10 chars in zh / 2–5 words in en).",
        "To import your memo & Strategic Anchor back into Prophex, return a JSON object matching:",
        "",
        "```json",
        _IMPORT_SCHEMA_EXAMPLE,
        "```",
        "",
    ]


def render_context_markdown(
    cockpit: ResearchCockpitResponse,
    *,
    scope: str,
    language: str,
) -> str:
    """将 0-Token 态势舱确定性事实渲染为 SOTA 模型最易消化的买方 Markdown 简报。"""
    lines: list[str] = [
        localize("research.bridge.markdown_title", language, scope=scope),
        "",
        f"- Generated At (UTC): `{cockpit.as_of.isoformat()}`",
        f"- Benchmark / Focus Symbol: `{cockpit.symbol}`",
        f"- Macro Regime / Pressure: `{cockpit.macro.regime}` / `{cockpit.macro.pressure}` — {cockpit.macro.summary}",
    ]
    lines.extend(_macro_section_lines(cockpit))
    lines.extend(_cycle_volume_section_lines(cockpit))
    lines.extend(_session_flow_section_lines(cockpit))
    lines.extend(_analogs_and_options_section_lines(cockpit))
    lines.extend(_breadth_section_lines(cockpit))
    lines.extend(_health_section_lines(cockpit))
    lines.extend(_import_instructions_lines())
    return "\n".join(lines)


class ResearchContextBridgeService:
    """将确定性态势快照自动落盘供外部 SOTA/Agent 读取，并支持严格校验导回研报与战略基线。"""

    def __init__(
        self,
        *,
        context_dir: Path,
        repository: ResearchRepository,
        cockpit: ResearchCockpitService,
        anchors: StrategicAnchorService,
        log_service: LogService | None = None,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._context_dir = context_dir
        self._repo = repository
        self._cockpit = cockpit
        self._anchors = anchors
        self._log = log_service
        self._now_fn = now_fn or clock.now

    @property
    def context_dir(self) -> Path:
        return self._context_dir

    def build_and_dump_bundle(
        self,
        cockpit: ResearchCockpitResponse,
        *,
        scope: str = "global",
        language: str = "zh-CN",
    ) -> ResearchContextBundleResponse:
        now = self._now_fn().astimezone(UTC)
        markdown = render_context_markdown(cockpit, scope=scope, language=language)
        raw_dump = cockpit.model_dump(mode="json")
        # 剔除与大空间战略无关的战术复盘聚合，保持外部事实包纯粹聚焦宏观与大盘。
        raw_dump.pop("report_review", None)
        payload: dict[str, object] = {
            "schema_version": 1,
            "generated_at": now.isoformat(),
            "scope": scope,
            "benchmark_symbol": cockpit.symbol,
            "cockpit": raw_dump,
        }
        self._write_snapshot_files(markdown=markdown, payload=payload)
        return ResearchContextBundleResponse(
            generated_at=now,
            scope=scope,
            benchmark_symbol=cockpit.symbol,
            snapshot_dir=str(self._context_dir),
            markdown=markdown,
            payload=payload,
        )

    def _write_snapshot_files(self, *, markdown: str, payload: dict[str, object]) -> None:
        try:
            _atomic_write_text(self._context_dir / "latest-strategic-context.md", markdown)
            _atomic_write_text(
                self._context_dir / "latest-strategic-context.json",
                json.dumps(payload, ensure_ascii=False, indent=2),
            )
            _atomic_write_text(self._context_dir / "AGENT-GUIDE.txt", _AGENT_GUIDE_TEXT)
        except OSError as exc:
            if self._log is not None:
                self._log.warning(
                    "gateway.research",
                    f"Failed to write external SOTA context snapshot: {exc}",
                    path=str(self._context_dir),
                )

    def import_external_document(self, request: ResearchImportRequest) -> ResearchDocument:
        now = self._now_fn().astimezone(UTC)
        focus_symbol = (request.symbol or "").strip().upper() or None
        benchmark_sym = focus_symbol or "BTCUSDT"
        cards, provenance = self._cockpit.collect_lens_evidence(
            lens=request.lens,
            symbol=benchmark_sym,
            allow_live_breadth=False,
            language=request.output_language,
        )
        provenance.insert(
            0,
            ResearchProvenanceEntry(
                source_kind="external_sota",
                label=localize(
                    "research.bridge.import_label",
                    request.output_language,
                    source_model=request.source_model.strip(),
                ),
                retrieved_at=now,
            ),
        )
        valid_card_ids = {c.card_id for c in cards}
        sections = [
            ResearchSection(
                section_id=f"sec_{idx + 1}",
                heading=clean_section_heading(sec.heading),
                body=sec.body.strip(),
                cited_card_ids=[cid for cid in sec.cited_card_ids if cid in valid_card_ids],
            )
            for idx, sec in enumerate(request.sections)
        ]

        clean_title, clean_summary, clean_sections, clean_rows, clean_counter = (
            enforce_research_document_emphasis(
                title=request.title.strip(),
                executive_summary=request.executive_summary.strip(),
                sections=sections,
                comparison_table=request.comparison_table,
                counter_evidence=[c.strip() for c in request.counter_evidence if c.strip()],
            )
        )

        research_id = f"res_{uuid4().hex[:12]}"
        anchor: StrategicAnchorCard | None = None
        if request.anchor is not None:
            anc_in = request.anchor
            anchor = StrategicAnchorCard(
                anchor_id=f"anc_{uuid4().hex[:12]}",
                research_id=research_id,
                symbol=focus_symbol,
                title=strip_emphasis_marks(anc_in.title.strip()),
                regime_label=anc_in.regime_label.strip()[:36]
                or localize("research.bridge.default_regime", request.output_language),
                strategic_bias=anc_in.strategic_bias,
                thesis=strip_emphasis_marks(anc_in.thesis.strip()),
                key_zones=anc_in.key_zones[:8],
                upcoming_risk_events=anc_in.upcoming_risk_events[:8],
                invalidation_price=anc_in.invalidation_price,
                invalidation_direction=anc_in.invalidation_direction,
                invalidation_macro_rule=anc_in.invalidation_macro_rule,
                invalidation_summary=strip_emphasis_marks(anc_in.invalidation_summary.strip()),
                expires_at=now + timedelta(days=anc_in.expires_days),
                is_active=False,
                guardrail_status="inactive",
                updated_at=now,
            )

        doc = ResearchDocument(
            research_id=research_id,
            lens=request.lens,
            symbol=focus_symbol,
            output_language=request.output_language,
            title=clean_title,
            question=(request.question or "").strip()
            or f"External SOTA ({request.source_model.strip()}) strategic synthesis",
            status="finalized",
            web_enabled=False,
            executive_summary=clean_summary,
            sections=clean_sections,
            comparison_table=clean_rows,
            counter_evidence=clean_counter,
            evidence_cards=cards,
            drill_rounds=[],
            next_branches=[],
            provenance=provenance,
            audit_warnings=[],
            anchor=anchor,
            created_at=now,
            updated_at=now,
        )
        doc = self._repo.save_document(doc)

        if request.activate_anchor and anchor is not None:
            activated = self._anchors.update_anchor(
                anchor.anchor_id,
                StrategicAnchorUpdateRequest(is_active=True),
            )
            doc = doc.model_copy(update={"anchor": activated})

        return doc
