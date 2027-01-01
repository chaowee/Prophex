"""战略研报与单点下钻提示词构建、安全 JSON 解析与信源/数值审计。"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from prophex_gateway.contracts.generated import (
    DirectionalBias,
    InvalidationDirection,
    ResearchLensId,
    StrategicZoneRole,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.research import (
    ResearchComparisonRow,
    ResearchDrillBranch,
    ResearchEvidenceCard,
    ResearchProvenanceEntry,
    ResearchSection,
    StrategicAnchorCard,
    StrategicZoneBand,
)
from prophex_gateway.services.infra.llm_json import parse_llm_json_object
from prophex_gateway.services.prompt_builder.pop_normalizer import (
    EMPHASIS_BOLD_PATTERN,
    EMPHASIS_TINT_SCAN_PATTERN,
    enforce_text_emphasis_budget,
    strip_emphasis_marks,
)

_DANGLING_EMPHASIS_RE = re.compile(r"(?<!\S)(?:!!|\+\+|\*\*)(?=\S)|(?<=\S)(?:!!|\+\+|\*\*)(?!\S)")
_INLINE_DANGLING_EMPHASIS_RE = re.compile(r"(?<=[，。；：、,!?;:(\[（【\s])(?:!!|\+\+|\*\*)(?=\S)")
_BACKTICKED_EXACT_EMPHASIS_RE = re.compile(
    r"`(\*\*[^*\n]+\*\*|(\+\+|--|!!)(?!\s)(?!\2)(?:[^\n]*?\S|\S)\2)`"
)

_LEADING_HEADING_INDEX_RE = re.compile(
    r"^(?:[①②③④⑤⑥⑦⑧⑨⑩]\s*|(?:维度|章节|第)?[一二三四五六七八九十0-9]+[、.．:：)\s]+)"
)
MAX_RESEARCH_BOLD_TOTAL = 10
MAX_RESEARCH_BOLD_PER_SECTION = 2
MAX_RESEARCH_TINT_PER_TYPE = 4


def build_synthesis_prompt(
    *,
    lens: ResearchLensId,
    symbol: str | None,
    question: str,
    evidence_cards: Sequence[ResearchEvidenceCard],
    web_snippets: Sequence[dict[str, str]],
    language: str,
) -> str:
    en = language == "en-US"
    compact_cards = [
        {
            "card_id": c.card_id,
            "kind": c.kind,
            "title": c.title,
            "summary": c.summary,
            "severity": c.severity,
            "facts": c.facts,
            "as_of": c.as_of.isoformat() if c.as_of else None,
        }
        for c in evidence_cards
    ]
    payload_text = json.dumps(
        {"cards": compact_cards, "web_sources": list(web_snippets)},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    panoramic_hint_en = (
        "For lens=panoramic_macro, structure the memo across the full top-down buy-side stack: "
        "(1) Macro liquidity & Fed net liquidity + cross-asset regime, "
        "(2) Cycle position & long-range volume terrain (POC/VA/LVN), "
        "(3) Global UTC session flow & derivatives/options positioning, "
        "(4) Historical cycle base-rate calibration (including 30D retest rate & failed dates), "
        "(5) Cross-market breadth & rotation (if available), "
        "(6) Three-scenario strategic outlook & mechanical invalidation guardrails.\n"
        if lens == "panoramic_macro"
        else ""
    )
    panoramic_hint_zh = (
        "当 lens=panoramic_macro 时，请按买方自上而下七维架构一次性打穿："
        "（1）宏观水龙头（美联储净流动性/实际利率/10Y-2Y/信用利差）与跨资产相关性体制；"
        "（2）大盘周期坐标（MA200 偏离/回撤/波动率）与长周期筹码地形（POC/价值区/LVN 真空带）；"
        "（3）亚欧美时段主动流与大资金行为；"
        "（4）期权墙定价与历史周期样本基率校准（含 30 日二次回踩率与失败日期）；"
        "（5）全市场广度与资金选美（若可用）；"
        "（6）未来 2–8 周三情景推演、战略区划与机械失效红线。\n"
        if lens == "panoramic_macro"
        else ""
    )
    if en:
        return (
            "You are Prophex's buy-side strategic macro & market-structure researcher. "
            "Synthesize ONLY from the provided deterministic evidence cards and optional web sources. "
            "Never fabricate numbers, probabilities, or dates. If a source is uncached or restricted, state it honestly.\n"
            "When web_sources are present, cross-check every external narrative against local tape/flow/macro evidence "
            "and explicitly flag divergences.\n"
            "Inline emphasis may use only four symmetric closed markers in executive_summary, section bodies, "
            "counter_evidence, and comparison_table stance: **…** neutral strong, ++…++ bullish/tailwind, "
            "--…-- bearish/headwind, !!…!! risk/invalidation warning (never wrap these markers in backticks `); "
            "at most 10 bold marks overall (2 per section), "
            "at most 4 per semantic tint, never nested, no HTML; write prose dashes with — rather than --; "
            "keep titles, headings, and numeric table cells plain.\n"
            "Formatting discipline: write pure English with comma-formatted prices (at most 2 decimals for BTC/major assets); "
            "always cite the explicit reference spot/close from the volume profile card instead of reverse-calculating spot from MA200; "
            "omit leading numbers in section headings (the UI adds 01/02 indices); structure each section body into 2–4 concise "
            "newline-separated bullet points (`- Lead: causal finding…`), never a dense single paragraph; "
            "keep anchor.regime_label short (2–5 words).\n"
            f"{panoramic_hint_en}"
            f"Lens: {lens} | Focus symbol: {symbol or 'Cross-Market (BTC Benchmark)'} | Question: {question}\n"
            f"Evidence JSON:\n{payload_text}\n\n"
            "Return STRICTLY one JSON object with keys:\n"
            "{\n"
            '  "title": "concise strategic title",\n'
            '  "executive_summary": "2-4 sentence verdict with key numbers anchored to card_ids",\n'
            '  "sections": [{"section_id": "s1", "heading": "...", "body": "...", "cited_card_ids": ["ev_..."]}],\n'
            '  "comparison_table": [{"subject": "...", "stage": "...", "key_levels": "...", "stance": "..."}],\n'
            '  "counter_evidence": ["explicit falsification or blind spot 1", "..."],\n'
            '  "next_branches": [{"branch_id": "b1", "label": "...", "rationale": "...", "suggested_prompt": "...", "suggested_operators": ["volume_profile"]}],\n'
            '  "anchor": {\n'
            '    "title": "short strategic anchor title",\n'
            '    "regime_label": "short regime tag",\n'
            '    "strategic_bias": "bullish|bearish|neutral",\n'
            '    "thesis": "concise strategic thesis for tactical Judge",\n'
            '    "key_zones": [{"role": "support|resistance|accumulate|no_chase_mid", "label": "...", "price_low": "0", "price_high": "0"}],\n'
            '    "upcoming_risk_events": ["..."],\n'
            '    "invalidation_price": "numeric string or null",\n'
            '    "invalidation_direction": "below|above|null",\n'
            '    "invalidation_macro_rule": "e.g. TIPS <= 2.0 or OAS >= 5.0 or VIX >= 30 or FED_NET_LIQ <= 5.5 or null",\n'
            '    "invalidation_summary": "clear sentence stating when this strategic thesis breaks",\n'
            '    "valid_days": 14\n'
            "  }\n"
            "}"
        )
    return (
        "你是 Prophex 的买方战略宏观与市场结构研究员。"
        "你只能基于下方确定性物证卡与可选联网信源做因果综合与战略区划，严禁编造任何未出现的数字、胜率或日期；"
        "凡未缓存或地区受限的数据源必须诚实说明。\n"
        "当提供 web_sources 时，必须用本地盘面/资金流/宏观物证交叉验真外部叙事，存在背离时显式点名。\n"
        "正文内联强调仅限四种闭合对称标记（仅用于 executive_summary、各章 body、counter_evidence 与对照表 stance 列）："
        "**…** 中性加重、++…++ 多头/顺风、--…-- 空头/逆风、!!…!! 风险/失效警示（严禁在标记外叠加反引号 `）；"
        "全篇加粗 ≤ 10 处且每段 ≤ 2 处，三种语义色各 ≤ 4 处，禁止嵌套与 HTML，破折号用 — 而非 --；"
        "标题、章名、价位列与基线卡标题保持纯文本。\n"
        "语言与排版纪律：全程使用地道中文金融书面语，严禁在正文照抄英文代码字段或状态枚举（如 net_base、buy_ratio、region_restricted、http_451、Market breadth、Cycle MA200）；"
        "价格与持仓量统一千分位且最多保留 2 位小数（禁止写出四位小数如 63363.1625）；直接引用筹码卡给出的现价/收盘价，严禁自行用 MA200 反推；"
        "章节 heading 禁止自带序号（界面会自动编号 01/02）；每章 body 必须拆成 2–4 条换行短要点（`- 小标题：核心因果论断……`），避免整段文字墙；"
        "anchor.regime_label 限 4–10 个汉字短标签（如「紧缩承压 · 熊市中继」）。\n"
        f"{panoramic_hint_zh}"
        f"研究透镜：{lens} | 焦点标的：{symbol or '全市场（BTC 基准）'} | 研究命题：{question}\n"
        f"确定性物证 JSON：\n{payload_text}\n\n"
        "严格只返回一个合法 JSON 对象，字段如下：\n"
        "{\n"
        '  "title": "克制的战略研报标题",\n'
        '  "executive_summary": "2–4 句核心战略结论，关键数字锚定自物证卡",\n'
        '  "sections": [{"section_id": "s1", "heading": "不含序号的章节名", "body": "- 要点一：紧凑因果正文\\n- 要点二：补充证据与边界", "cited_card_ids": ["ev_..."]}],\n'
        '  "comparison_table": [{"subject": "标的/市场", "stage": "所处阶段", "key_levels": "关键边界", "stance": "应对倾向"}],\n'
        '  "counter_evidence": ["反证或潜在盲区 1", "反证 2"],\n'
        '  "next_branches": [{"branch_id": "b1", "label": "下一步深潜按钮名", "rationale": "为何值得深挖", "suggested_prompt": "具体追问", "suggested_operators": ["volume_profile"]}],\n'
        '  "anchor": {\n'
        '    "title": "战略基线卡简短标题",\n'
        '    "regime_label": "4–10字精炼体制标签",\n'
        '    "strategic_bias": "bullish|bearish|neutral",\n'
        '    "thesis": "供战术层 Judge 对照的精炼战略判断",\n'
        '    "key_zones": [{"role": "support|resistance|accumulate|no_chase_mid", "label": "区间说明", "price_low": "数字串", "price_high": "数字串"}],\n'
        '    "upcoming_risk_events": ["前方宏观或交割风险事件"],\n'
        '    "invalidation_price": "纯数字价格或 null",\n'
        '    "invalidation_direction": "below|above|null",\n'
        '    "invalidation_macro_rule": "机读规则如 TIPS <= 2.0、OAS >= 5.0、VIX >= 30、FED_NET_LIQ <= 5.5 或 null",\n'
        '    "invalidation_summary": "一句话说明何种客观事实出现即证伪本战略",\n'
        '    "valid_days": 14\n'
        "  }\n"
        "}"
    )


def parse_json_object(raw: str) -> dict[str, object]:
    try:
        return dict(parse_llm_json_object(raw, allow_leading_prose=True).payload)
    except (ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Model did not return a valid JSON object: {exc}") from exc


def clean_section_heading(raw_heading: str) -> str:
    """剥离模型自加的前导序号（如 ① / 一、 / 维度一：），避免与前端 01/02 章节号重复。"""
    stripped = raw_heading.strip()
    return _LEADING_HEADING_INDEX_RE.sub("", stripped).strip() or stripped


def extract_sections(raw_sections: object, valid_card_ids: set[str]) -> list[ResearchSection]:
    if not isinstance(raw_sections, list):
        return []
    out: list[ResearchSection] = []
    for idx, item in enumerate(raw_sections[:8]):
        if not isinstance(item, dict):
            continue
        heading = clean_section_heading(str(item.get("heading") or ""))
        body = str(item.get("body") or "").strip()
        if not heading or not body:
            continue
        raw_cited = item.get("cited_card_ids")
        cited = (
            [str(cid) for cid in raw_cited if isinstance(cid, str) and cid in valid_card_ids]
            if isinstance(raw_cited, list)
            else []
        )
        out.append(
            ResearchSection(
                section_id=str(item.get("section_id") or f"sec_{idx + 1}"),
                heading=heading,
                body=body,
                cited_card_ids=cited,
            )
        )
    return out


def extract_comparison_rows(raw_rows: object) -> list[ResearchComparisonRow]:
    if not isinstance(raw_rows, list):
        return []
    out: list[ResearchComparisonRow] = []
    for item in raw_rows[:10]:
        if not isinstance(item, dict):
            continue
        subject = str(item.get("subject") or "").strip()
        if not subject:
            continue
        out.append(
            ResearchComparisonRow(
                subject=subject,
                stage=str(item.get("stage") or "-").strip(),
                key_levels=str(item.get("key_levels") or "-").strip(),
                stance=str(item.get("stance") or "-").strip(),
            )
        )
    return out


def extract_branches(raw_branches: object) -> list[ResearchDrillBranch]:
    if not isinstance(raw_branches, list):
        return []
    out: list[ResearchDrillBranch] = []
    for idx, item in enumerate(raw_branches[:4]):
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        prompt = str(item.get("suggested_prompt") or "").strip()
        if not label or not prompt:
            continue
        ops_raw = item.get("suggested_operators")
        ops = [str(x) for x in ops_raw if isinstance(x, str)] if isinstance(ops_raw, list) else []
        out.append(
            ResearchDrillBranch(
                branch_id=str(item.get("branch_id") or f"br_{idx + 1}"),
                label=label,
                rationale=str(item.get("rationale") or "").strip(),
                suggested_prompt=prompt,
                suggested_operators=ops[:3],
            )
        )
    return out


def extract_zones(raw_zones: object) -> list[StrategicZoneBand]:
    if not isinstance(raw_zones, list):
        return []
    role_map: dict[str, StrategicZoneRole] = {
        "support": "support",
        "resistance": "resistance",
        "accumulate": "accumulate",
        "no_chase_mid": "no_chase_mid",
    }
    out: list[StrategicZoneBand] = []
    for item in raw_zones[:6]:
        if not isinstance(item, dict):
            continue
        role = role_map.get(str(item.get("role") or "support").strip(), "support")
        lo = str(item.get("price_low") or "").strip()
        hi = str(item.get("price_high") or "").strip()
        label = str(item.get("label") or "").strip()
        if not lo or not hi or not label:
            continue
        out.append(
            StrategicZoneBand(
                role=role,
                label=label,
                price_low=lo,
                price_high=hi,
            )
        )
    return out


def audit_research_provenance(
    provenance: list[ResearchProvenanceEntry], *, now: datetime, language: str
) -> list[str]:
    """核对外部信源时效与缺失发布日期并产出诚实审计提示。"""
    warnings: list[str] = []
    stale_count = 0
    missing_date_count = 0
    for idx, entry in enumerate(provenance):
        if entry.source_kind != "web":
            continue
        if not entry.published_at:
            missing_date_count += 1
            provenance[idx] = entry.model_copy(update={"stale_warning": True})
            continue
        try:
            pub = datetime.fromisoformat(entry.published_at[:10]).replace(tzinfo=UTC)
            if (now.astimezone(UTC) - pub).days > 30:
                stale_count += 1
                provenance[idx] = entry.model_copy(update={"stale_warning": True})
        except ValueError:
            missing_date_count += 1
            provenance[idx] = entry.model_copy(update={"stale_warning": True})
    if missing_date_count:
        warnings.append(localize("research.audit.missing_date", language, count=missing_date_count))
    if stale_count:
        warnings.append(localize("research.audit.stale", language, count=stale_count))
    return warnings


def _unwrap_backticked_emphasis(text: str) -> str:
    """剥离模型误加在合法强调标记外侧的成对反引号（例如 `--文本--` → --文本--）。"""
    if "`" not in text:
        return text
    return _BACKTICKED_EXACT_EMPHASIS_RE.sub(r"\1", text)


def _clean_plain_gap(gap: str) -> str:
    cleaned = _INLINE_DANGLING_EMPHASIS_RE.sub("", gap)
    return _DANGLING_EMPHASIS_RE.sub("", cleaned)


def _strip_dangling_emphasis_tokens(text: str) -> str:
    """保留预算内合法闭合强调对，仅清除普通文本片段中模型漏闭合的孤立 `!!` / `++` / `**` 残片。"""
    if not text or not any(tok in text for tok in ("!!", "++", "**")):
        return text
    protected: list[tuple[int, int]] = []
    for match in EMPHASIS_BOLD_PATTERN.finditer(text):
        protected.append((match.start(), match.end()))
    cursor = 0
    for start, end in list(protected):
        if start > cursor:
            for tint in EMPHASIS_TINT_SCAN_PATTERN.finditer(text, cursor, start):
                protected.append((tint.start(), tint.end()))
        cursor = end
    if cursor < len(text):
        for tint in EMPHASIS_TINT_SCAN_PATTERN.finditer(text, cursor):
            protected.append((tint.start(), tint.end()))
    protected.sort()
    out: list[str] = []
    pos = 0
    for start, end in protected:
        if start < pos:
            continue
        if start > pos:
            out.append(_clean_plain_gap(text[pos:start]))
        out.append(text[start:end])
        pos = end
    if pos < len(text):
        out.append(_clean_plain_gap(text[pos:]))
    return "".join(out)


def enforce_research_document_emphasis(
    *,
    title: str,
    executive_summary: str,
    sections: Sequence[ResearchSection],
    comparison_table: Sequence[ResearchComparisonRow],
    counter_evidence: Sequence[str],
) -> tuple[
    str,
    str,
    list[ResearchSection],
    list[ResearchComparisonRow],
    list[str],
]:
    """对战略研报执行与战术报告同构的行内语义强调预算执法，并剥离非承载字段与孤立未闭合残片。"""
    bold_total_left = [MAX_RESEARCH_BOLD_TOTAL]
    tint_left = {
        "bull": MAX_RESEARCH_TINT_PER_TYPE,
        "bear": MAX_RESEARCH_TINT_PER_TYPE,
        "warn": MAX_RESEARCH_TINT_PER_TYPE,
    }

    clean_title = _strip_dangling_emphasis_tokens(
        strip_emphasis_marks(_unwrap_backticked_emphasis(title))
    )
    clean_summary, _, _ = enforce_text_emphasis_budget(
        _unwrap_backticked_emphasis(executive_summary),
        bold_report_left=bold_total_left,
        bold_section_left=MAX_RESEARCH_BOLD_PER_SECTION,
        tint_left=tint_left,
    )
    clean_summary = _strip_dangling_emphasis_tokens(clean_summary)

    clean_sections: list[ResearchSection] = []
    for sec in sections:
        clean_body, _, _ = enforce_text_emphasis_budget(
            _unwrap_backticked_emphasis(sec.body),
            bold_report_left=bold_total_left,
            bold_section_left=MAX_RESEARCH_BOLD_PER_SECTION,
            tint_left=tint_left,
        )
        clean_sections.append(
            sec.model_copy(
                update={
                    "heading": _strip_dangling_emphasis_tokens(
                        strip_emphasis_marks(_unwrap_backticked_emphasis(sec.heading))
                    ),
                    "body": _strip_dangling_emphasis_tokens(clean_body),
                }
            )
        )

    clean_rows: list[ResearchComparisonRow] = []
    for row in comparison_table:
        clean_stance, _, _ = enforce_text_emphasis_budget(
            _unwrap_backticked_emphasis(row.stance),
            bold_report_left=bold_total_left,
            bold_section_left=1,
            tint_left=tint_left,
        )
        clean_rows.append(
            row.model_copy(
                update={
                    "subject": _strip_dangling_emphasis_tokens(
                        strip_emphasis_marks(_unwrap_backticked_emphasis(row.subject))
                    ),
                    "stage": _strip_dangling_emphasis_tokens(
                        strip_emphasis_marks(_unwrap_backticked_emphasis(row.stage))
                    ),
                    "key_levels": _strip_dangling_emphasis_tokens(
                        strip_emphasis_marks(_unwrap_backticked_emphasis(row.key_levels))
                    ),
                    "stance": _strip_dangling_emphasis_tokens(clean_stance),
                }
            )
        )

    clean_counter: list[str] = []
    counter_bold_left = MAX_RESEARCH_BOLD_PER_SECTION
    for item in counter_evidence:
        cleaned_item, counter_bold_left, _ = enforce_text_emphasis_budget(
            _unwrap_backticked_emphasis(item),
            bold_report_left=bold_total_left,
            bold_section_left=counter_bold_left,
            tint_left=tint_left,
        )
        clean_counter.append(_strip_dangling_emphasis_tokens(cleaned_item))

    return clean_title, clean_summary, clean_sections, clean_rows, clean_counter


def build_anchor_from_payload(
    *,
    raw_anchor: object,
    research_id: str,
    symbol: str | None,
    fallback_title: str,
    fallback_thesis: str,
    now: datetime,
    language: str = "zh-CN",
) -> StrategicAnchorCard:
    """将模型输出中的战略基线块规范化为 `StrategicAnchorCard`。"""
    data = raw_anchor if isinstance(raw_anchor, dict) else {}
    bias_raw = str(data.get("strategic_bias") or "neutral").strip().lower()
    bias: DirectionalBias = (
        "bullish" if bias_raw == "bullish" else "bearish" if bias_raw == "bearish" else "neutral"
    )
    valid_days_raw = data.get("valid_days")
    valid_days = (
        max(1, min(int(valid_days_raw), 90))
        if isinstance(valid_days_raw, (int, float)) and not isinstance(valid_days_raw, bool)
        else 14
    )
    inv_price_raw = data.get("invalidation_price")
    inv_price = (
        str(inv_price_raw).strip()
        if inv_price_raw is not None
        and str(inv_price_raw).strip().lower() not in {"", "null", "none"}
        else None
    )
    inv_dir_raw = str(data.get("invalidation_direction") or "").strip().lower()
    inv_dir: InvalidationDirection | None = (
        "below" if inv_dir_raw == "below" else "above" if inv_dir_raw == "above" else None
    )
    macro_rule_raw = data.get("invalidation_macro_rule")
    macro_rule = (
        str(macro_rule_raw).strip()
        if macro_rule_raw is not None
        and str(macro_rule_raw).strip().lower() not in {"", "null", "none"}
        else None
    )
    events_raw = data.get("upcoming_risk_events")
    events = (
        [str(x).strip() for x in events_raw if isinstance(x, str) and str(x).strip()][:5]
        if isinstance(events_raw, list)
        else []
    )
    return StrategicAnchorCard(
        anchor_id=f"anc_{uuid4().hex[:12]}",
        research_id=research_id,
        symbol=symbol,
        title=strip_emphasis_marks(str(data.get("title") or fallback_title).strip())[:120],
        regime_label=str(
            data.get("regime_label") or localize("research.service.anchor.default_regime", language)
        ).strip()[:36],
        strategic_bias=bias,
        thesis=strip_emphasis_marks(str(data.get("thesis") or fallback_thesis).strip())[:1000],
        key_zones=extract_zones(data.get("key_zones")),
        upcoming_risk_events=events,
        invalidation_price=inv_price,
        invalidation_direction=inv_dir,
        invalidation_macro_rule=macro_rule,
        invalidation_summary=strip_emphasis_marks(
            str(data.get("invalidation_summary") or "").strip()
        ),
        expires_at=now + timedelta(days=valid_days),
        is_active=False,
        guardrail_status="inactive",
        updated_at=now,
    )
