import { useEffect, useMemo, useRef, useState } from "react";
import { Bell, Check } from "lucide-react";

import { createPriceAlert, usePriceAlerts } from "@/ui/lib/alerts-client";
import { notifyDesktopPdfExportSettled } from "@/ui/lib/export-save";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { EmphasisText } from "@/ui/pages/workspace/report-emphasis";
import { registerPrintLifecycle } from "@/ui/pages/workspace/report-export";
import { formatReportNumber, formatReportRange } from "@/ui/pages/workspace/report-numbers";
import { DocumentExportMenu } from "@/ui/patterns/document-export-menu";
import { Button } from "@/ui/primitives/button";
import { TextInput } from "@/ui/primitives/text-input";

import { ResearchMemoAuditDrawer } from "./ResearchMemoAuditDrawer";
import { ResearchMemoEvidenceRail } from "./ResearchMemoEvidenceRail";
import {
  exportResearchHtml,
  exportResearchMarkdown,
  printResearchMemo,
  researchExportBaseName,
} from "./research-export";
import {
  extractStrategicCoordinates,
  GUARDRAIL_STATUS_LABELS,
  RESEARCH_LENS_LABELS,
  splitResearchSectionBlocks,
  STRATEGIC_BIAS_LABELS,
  STRATEGIC_ZONE_ROLE_LABELS,
  strategicBiasTone,
  strategicZoneTone,
} from "./research-labels";
import type { ResearchDocument } from "./research-types";

export interface ResearchMemoViewProps {
  doc: ResearchDocument;
  updatingAnchor: boolean;
  onBackToCockpit: () => void;
  onDelete: (researchId: string) => void;
  onAskInChat?: (researchId: string, symbol: string | null) => void;
  onToggleAnchor: (
    anchorId: string,
    nextActive: boolean,
    patch?: { title?: string; invalidation_price?: string | null },
  ) => void;
  onInspectSymbol?: (symbol: string) => void;
}

export function ResearchMemoView({
  doc,
  updatingAnchor,
  onBackToCockpit,
  onDelete,
  onAskInChat,
  onToggleAnchor,
  onInspectSymbol,
}: ResearchMemoViewProps) {
  const t = useT();
  const notify = useOptionalNotify();
  const priceAlerts = usePriceAlerts();
  const memoRef = useRef<HTMLElement | null>(null);
  const [invDraft, setInvDraft] = useState(doc.anchor?.invalidation_price ?? "");
  const [alertStatus, setAlertStatus] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [bindingAlert, setBindingAlert] = useState(false);

  const printBaseName = researchExportBaseName(doc);
  useEffect(() => {
    return registerPrintLifecycle(
      "details.research-memo__details",
      printBaseName,
      () => memoRef.current,
      (settled) => notifyDesktopPdfExportSettled(notify, t, settled),
    );
  }, [notify, printBaseName, t]);

  useEffect(() => {
    setInvDraft(doc.anchor?.invalidation_price ?? "");
    setAlertStatus(null);
  }, [doc.anchor?.anchor_id, doc.anchor?.invalidation_price]);

  const anchor = doc.anchor ?? null;
  const invDraftDirty = Boolean(anchor) && invDraft.trim() !== (anchor?.invalidation_price ?? "").trim();
  const alertTargetSymbol = anchor?.symbol ?? doc.symbol ?? "BTCUSDT";
  const trimmedInv = invDraft.trim();
  const alreadyArmed = useMemo(
    () =>
      Boolean(
        trimmedInv &&
        priceAlerts.some(
          (item) =>
            item.symbol === alertTargetSymbol && item.status === "armed" && item.price_low.trim() === trimmedInv,
        ),
      ),
    [alertTargetSymbol, priceAlerts, trimmedInv],
  );
  const biasTone = strategicBiasTone(anchor?.strategic_bias);
  const coordinates = useMemo(() => extractStrategicCoordinates(doc, t), [doc, t]);
  const railCardCount = useMemo(
    () => doc.evidence_cards.filter((card) => card.kind !== "web_evidence").length,
    [doc.evidence_cards],
  );
  const hasRightRail = railCardCount > 0;

  const handleBindInvalidationAlert = async () => {
    if (!anchor || !trimmedInv || alreadyArmed) return;
    setBindingAlert(true);
    setAlertStatus(null);
    try {
      await createPriceAlert({
        symbol: alertTargetSymbol,
        source_kind: "manual",
        condition: anchor.invalidation_direction === "above" ? "cross_up" : "cross_down",
        trigger_mode: "close",
        timeframe: "4h",
        price_low: trimmedInv,
        label: `${anchor.title} (${t("战略证伪位")})`,
      });
      const okMsg = t("已为 {symbol} 证伪位 {price} 创建本地触价提醒。", {
        symbol: alertTargetSymbol,
        price: trimmedInv,
      });
      setAlertStatus({ tone: "ok", text: okMsg });
      notify?.success(t("已为战略证伪位创建本地触价提醒。"), { key: "research-anchor-alert", scope: "research" });
    } catch {
      const errMsg = t("创建触价提醒失败，请确认价位有效。");
      setAlertStatus({ tone: "error", text: errMsg });
      notify?.error(errMsg, { key: "research-anchor-alert", scope: "research" });
    } finally {
      setBindingAlert(false);
    }
  };

  return (
    <article className="research-memo" data-testid="research-memo" ref={memoRef}>
      <header className="page-head research-memo__head">
        <div className="page-head__intro research-memo__intro">
          <h1 className="research-memo__title">{doc.title}</h1>
          <p className="research-memo__meta">
            {doc.document_no ? (
              <span className="report-page__meta-doc-no">{`${t("编号 {no}", { no: doc.document_no })} · `}</span>
            ) : null}
            {doc.symbol ?? t("全市场")} · {t(RESEARCH_LENS_LABELS[doc.lens])} · {formatTimestampOrDash(doc.updated_at)}
          </p>
        </div>
        {doc.document_no ? (
          <span className="report-page__doc-no-stamp" data-testid="research-doc-no-stamp">
            {doc.document_no}
          </span>
        ) : null}
        <div className="page-head__actions research-memo__actions">
          {onAskInChat ? (
            <Button size="compact" variant="quiet" onClick={() => onAskInChat(doc.research_id, doc.symbol ?? null)}>
              {t("在会话中提问")}
            </Button>
          ) : null}
          <DocumentExportMenu
            menuLabel={t("导出研报")}
            onExportHtml={() => exportResearchHtml(doc)}
            onExportMarkdown={() => exportResearchMarkdown(doc)}
            onPrint={() => printResearchMemo(doc)}
          />
          <Button size="compact" variant="danger-ghost" onClick={() => onDelete(doc.research_id)}>
            {t("删除")}
          </Button>
          <Button size="compact" variant="quiet" onClick={onBackToCockpit}>
            {t("返回态势舱")}
          </Button>
        </div>
      </header>

      <div className="research-memo__sheet">
        <div className={anchor ? "research-memo__hero" : "research-memo__hero research-memo__hero--single"}>
          <section className="research-memo__hero-verdict" aria-label={t("核心战略结论")}>
            <div className="research-memo__verdict-head">
              <h2>{t("核心战略结论")}</h2>
              {anchor?.regime_label ? <span className="report-page__ruling-stamp">{anchor.regime_label}</span> : null}
            </div>

            <dl className="report-rail__facts report-page__stance-strip">
              {anchor ? (
                <>
                  <div>
                    <dt>{t("战略方向")}</dt>
                    <dd>
                      <span className={`research-dir-stamp research-dir-stamp--${biasTone}`}>
                        <span className={`research-dot research-dot--${biasTone}`} aria-hidden="true" />
                        <span>{t(STRATEGIC_BIAS_LABELS[anchor.strategic_bias])}</span>
                      </span>
                    </dd>
                  </div>
                  <div>
                    <dt>{t("基线状态")}</dt>
                    <dd>{t(GUARDRAIL_STATUS_LABELS[anchor.is_active ? "active" : anchor.guardrail_status])}</dd>
                  </div>
                </>
              ) : null}
              <div>
                <dt>{t("研究视角")}</dt>
                <dd>{doc.symbol ? doc.symbol : t("全市场 · BTC 基准")}</dd>
              </div>
            </dl>

            <p className="research-memo__summary-text" lang={doc.output_language}>
              <EmphasisText text={doc.executive_summary} />
            </p>

            <div className="research-memo__hero-bottom">
              {coordinates.length >= 2 ? (
                <dl className="report-page__coord-strip" data-testid="research-hero-coordinates">
                  {coordinates.map((item) => (
                    <div key={item.label}>
                      <dt>{item.label}</dt>
                      <dd>{item.value}</dd>
                    </div>
                  ))}
                </dl>
              ) : null}

              {doc.audit_warnings.length > 0 ? (
                <div className="research-memo__warnings" role="status">
                  {doc.audit_warnings.map((w) => (
                    <p key={w}>{w}</p>
                  ))}
                </div>
              ) : null}
            </div>
          </section>

          {anchor ? (
            <section
              className="research-memo__hero-ticket"
              data-testid="strategic-anchor-card"
              aria-label={t("战略基线票据")}
            >
              <div className="research-anchor-ticket__head">
                <h2>{t("战略基线票据")}</h2>
                <span className="report-page__ruling-stamp research-anchor-ticket__status">
                  <span
                    className={`research-dot research-dot--${anchor.is_active ? "bull" : "neutral"}`}
                    aria-hidden="true"
                  />
                  <span>{t(GUARDRAIL_STATUS_LABELS[anchor.is_active ? "active" : anchor.guardrail_status])}</span>
                </span>
              </div>

              <h3 className="research-anchor-ticket__title">{anchor.title}</h3>
              <p className="research-anchor-ticket__thesis">
                <EmphasisText text={anchor.thesis} />
              </p>

              {anchor.key_zones.length > 0 ? (
                <div className="research-anchor-zones" aria-label={t("战略区划价格带")}>
                  <span className="research-ticket-ledger__label">{t("战略区划价格带")}</span>
                  <ul className="research-zone-list">
                    {anchor.key_zones.slice(0, 5).map((zone, zIdx) => {
                      const zTone = strategicZoneTone(zone.role);
                      return (
                        <li key={`${zone.role}-${zIdx}`} className="research-zone-list__row">
                          <div className="research-zone-list__head">
                            <span className="research-zone-list__role">
                              <span className={`research-dot research-dot--${zTone}`} aria-hidden="true" />
                              <span>{t(STRATEGIC_ZONE_ROLE_LABELS[zone.role])}</span>
                            </span>
                            <span className="research-zone-list__range">
                              {formatReportRange(`${zone.price_low} - ${zone.price_high}`)}
                            </span>
                          </div>
                          <span className="research-zone-list__label">{zone.label}</span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : null}

              <div className="research-ticket-ledger">
                <div className="research-ticket-ledger__cell">
                  <label className="research-ticket-ledger__label" htmlFor={`anchor-inv-${anchor.anchor_id}`}>
                    {t("战略证伪价")}
                  </label>
                  <TextInput
                    id={`anchor-inv-${anchor.anchor_id}`}
                    size="dense"
                    inputMode="decimal"
                    className="type-data-md research-ticket-ledger__screen-only"
                    value={invDraft}
                    onChange={(event) => setInvDraft(event.target.value)}
                    placeholder={t("输入触发失效的价格")}
                  />
                  <span className="research-ticket-ledger__value research-ticket-ledger__print-only">
                    {trimmedInv ? formatReportNumber(trimmedInv) : "--"}
                  </span>
                </div>
                <div className="research-ticket-ledger__cell">
                  <span className="research-ticket-ledger__label">{t("本地触价守护")}</span>
                  <Button
                    size="dense"
                    variant="quiet"
                    className="research-ticket-ledger__alert-btn"
                    leadingIcon={
                      alreadyArmed ? <Check size={13} aria-hidden="true" /> : <Bell size={13} aria-hidden="true" />
                    }
                    disabled={bindingAlert || !trimmedInv || alreadyArmed}
                    onClick={() => void handleBindInvalidationAlert()}
                  >
                    {bindingAlert
                      ? t("创建中…")
                      : alreadyArmed
                        ? t("已设防 {symbol}", { symbol: alertTargetSymbol })
                        : t("绑定 {symbol} 提醒", { symbol: alertTargetSymbol })}
                  </Button>
                  <span className="research-ticket-ledger__value research-ticket-ledger__print-only">
                    {t("{symbol}（应用内设防）", { symbol: alertTargetSymbol })}
                  </span>
                </div>
              </div>

              {anchor.invalidation_macro_rule ? (
                <p className="research-anchor-ticket__rule">
                  {t("宏观自动失效红线：{rule}", { rule: anchor.invalidation_macro_rule })}
                </p>
              ) : null}
              {anchor.upcoming_risk_events.length > 0 ? (
                <div className="research-anchor-events">
                  <span className="research-ticket-ledger__label">{t("前方风险事件")}</span>
                  <ul>
                    {anchor.upcoming_risk_events.slice(0, 4).map((ev) => (
                      <li key={ev}>{ev}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {anchor.guardrail_reason ? (
                <p className="research-anchor-ticket__rule">{anchor.guardrail_reason}</p>
              ) : null}
              {alertStatus ? (
                <p
                  className={
                    alertStatus.tone === "error" ? "report-decision-stamp__error" : "research-anchor-ticket__rule"
                  }
                  role={alertStatus.tone === "error" ? "alert" : "status"}
                >
                  {alertStatus.text}
                </p>
              ) : null}

              <div className="research-anchor-ticket__actions">
                {onInspectSymbol ? (
                  <Button size="dense" variant="quiet" onClick={() => onInspectSymbol(alertTargetSymbol)}>
                    {t("回图表查看")}
                  </Button>
                ) : null}
                {anchor.is_active && invDraftDirty ? (
                  <Button
                    size="dense"
                    variant="solid"
                    disabled={updatingAnchor}
                    onClick={() =>
                      onToggleAnchor(anchor.anchor_id, true, {
                        invalidation_price: invDraft.trim() || null,
                      })
                    }
                  >
                    {t("保存证伪价")}
                  </Button>
                ) : null}
                <Button
                  size="dense"
                  variant={anchor.is_active ? "quiet" : "solid"}
                  disabled={updatingAnchor}
                  onClick={() =>
                    onToggleAnchor(anchor.anchor_id, !anchor.is_active, {
                      invalidation_price: invDraft.trim() || null,
                    })
                  }
                >
                  {anchor.is_active ? t("停用战略基线") : t("设为生效战略基线")}
                </Button>
              </div>
            </section>
          ) : null}
        </div>

        <div className={hasRightRail ? "research-memo__body" : "research-memo__body research-memo__body--single"}>
          <div className="research-memo__main">
            <div className="report-narrative">
              {doc.sections.map((section, idx) => {
                const blocks = splitResearchSectionBlocks(section.body);
                return (
                  <section key={section.section_id} className="report-narrative__chapter">
                    <div className="research-memo__chapter-bar">
                      <div className="report-narrative__chapter-head">
                        <span className="report-narrative__chapter-index">{String(idx + 1).padStart(2, "0")}</span>
                        <h3>{section.heading}</h3>
                      </div>
                    </div>
                    <div className="research-memo__chapter-body" lang={doc.output_language}>
                      {blocks.map((block, bIdx) =>
                        block.kind === "paragraph" ? (
                          <p key={`${section.section_id}-p-${bIdx}`} className="research-memo__para">
                            <EmphasisText text={block.text} />
                          </p>
                        ) : (
                          <ul
                            key={`${section.section_id}-u-${bIdx}`}
                            className="report-narrative__points research-memo__points"
                          >
                            {block.items.map((item, iIdx) => (
                              <li key={`${section.section_id}-i-${bIdx}-${iIdx}`}>
                                {item.lead ? (
                                  <strong className="research-memo__point-lead">
                                    <EmphasisText text={t("{lead}：", { lead: item.lead })} />
                                  </strong>
                                ) : null}
                                <EmphasisText text={item.text} />
                              </li>
                            ))}
                          </ul>
                        ),
                      )}
                    </div>
                  </section>
                );
              })}
            </div>

            {doc.comparison_table.length > 0 ? (
              <section className="research-memo__table-wrap">
                <h3>{t("横向对照矩阵")}</h3>
                <table className="research-table">
                  <thead>
                    <tr>
                      <th>{t("标的 / 对象")}</th>
                      <th>{t("所处阶段")}</th>
                      <th>{t("关键价位")}</th>
                      <th>{t("策略立场")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {doc.comparison_table.map((row) => (
                      <tr key={`${row.subject}-${row.stage}`}>
                        <td>{row.subject}</td>
                        <td>{row.stage}</td>
                        <td className="research-table__levels">{row.key_levels}</td>
                        <td>
                          <EmphasisText text={row.stance} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ) : null}
          </div>

          {hasRightRail ? (
            <aside className="research-memo__rail" aria-label={t("确定性物证与图表")}>
              <h2 className="research-memo__rail-title">{t("确定性物证与图表")}</h2>
              <ResearchMemoEvidenceRail cards={doc.evidence_cards} />
            </aside>
          ) : null}
        </div>

        <ResearchMemoAuditDrawer doc={doc} />
      </div>
    </article>
  );
}
