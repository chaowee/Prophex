import { useEffect, useMemo, useRef } from "react";

import { notifyDesktopPdfExportSettled } from "@/ui/lib/export-save";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";
import { registerPrintLifecycle } from "@/ui/domains/report/report-export";
import { DocumentExportMenu } from "@/ui/patterns/document-export-menu";
import { Button } from "@/ui/primitives/button";

import { ResearchMemoAnchorTicket } from "./ResearchMemoAnchorTicket";
import { ResearchMemoAuditDrawer } from "./ResearchMemoAuditDrawer";
import { ResearchMemoEvidenceRail } from "./ResearchMemoEvidenceRail";
import { ResearchMemoHeroVerdict } from "./ResearchMemoHeroVerdict";
import {
  exportResearchHtml,
  exportResearchMarkdown,
  printResearchMemo,
  researchExportBaseName,
} from "./research-export";
import { extractStrategicCoordinates, RESEARCH_LENS_LABELS, splitResearchSectionBlocks } from "./research-labels";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

interface ResearchMemoViewProps {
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
  const memoRef = useRef<HTMLElement | null>(null);

  const printBaseName = researchExportBaseName(doc);
  useEffect(() => {
    return registerPrintLifecycle(
      "details.research-memo__details",
      printBaseName,
      () => memoRef.current,
      (settled) => notifyDesktopPdfExportSettled(notify, t, settled),
    );
  }, [notify, printBaseName, t]);

  const anchor = doc.anchor ?? null;
  const coordinates = useMemo(() => extractStrategicCoordinates(doc, t), [doc, t]);
  const railCardCount = useMemo(
    () => doc.evidence_cards.filter((card) => card.kind !== "web_evidence").length,
    [doc.evidence_cards],
  );
  const hasRightRail = railCardCount > 0;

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
          <ResearchMemoHeroVerdict doc={doc} coordinates={coordinates} />
          {anchor ? (
            <ResearchMemoAnchorTicket
              anchor={anchor}
              docSymbol={doc.symbol}
              updatingAnchor={updatingAnchor}
              onToggleAnchor={onToggleAnchor}
              onInspectSymbol={onInspectSymbol}
            />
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
