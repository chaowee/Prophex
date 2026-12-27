import { ChevronRight } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";

import { PROVENANCE_SOURCE_LABELS } from "./research-labels";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

/** 战略研报底部反证与证据溯源抽屉；纸面打印时由外层打印生命周期临时收起并在打印后还原。 */
export function ResearchMemoAuditDrawer({ doc }: { doc: ResearchDocument }) {
  const t = useT();

  if (doc.counter_evidence.length === 0 && doc.provenance.length === 0) return null;

  return (
    <details className="research-memo__details">
      <summary className="report-fold-summary research-memo__details-summary">
        <ChevronRight size={14} strokeWidth={2} className="report-fold-chevron" aria-hidden="true" />
        <span>{t("反证、证伪条件与证据溯源（{count} 条）", { count: doc.provenance.length })}</span>
        <span className="report-fold-summary__print-hint">{t("含完整溯源，可在应用或 HTML 中查看")}</span>
      </summary>
      <div className="research-memo__details-body">
        <div className="research-memo__details-main">
          <h3>{t("反证与证伪条件")}</h3>
          {doc.counter_evidence.length > 0 ? (
            <ul className="report-narrative__points research-memo__points">
              {doc.counter_evidence.map((item) => (
                <li key={item}>
                  <EmphasisText text={item} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="research-card__hint">{t("本篇未额外列出独立反证条目。")}</p>
          )}
        </div>
        <div className="research-memo__details-rail">
          <h3>{t("证据溯源台账")}</h3>
          {doc.provenance.length > 0 ? (
            <ul className="research-provenance__list">
              {doc.provenance.map((entry, idx) => (
                <li key={`${entry.label}-${idx}`}>
                  <span className="research-provenance__kind">{t(PROVENANCE_SOURCE_LABELS[entry.source_kind])}</span>
                  <span className="research-provenance__label">
                    {entry.url && /^https?:\/\//i.test(entry.url) ? (
                      <a className="research-provenance__link" href={entry.url} target="_blank" rel="noreferrer">
                        {entry.label}
                      </a>
                    ) : (
                      entry.label
                    )}
                    {entry.published_at ? ` (${entry.published_at.slice(0, 10)})` : ""}
                    {entry.stale_warning ? ` · ${t("来源偏旧")}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="research-card__hint">{t("暂无溯源记录。")}</p>
          )}
        </div>
      </div>
    </details>
  );
}
