import { useT } from "@/ui/lib/i18n/ui-language";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";

import { GUARDRAIL_STATUS_LABELS, STRATEGIC_BIAS_LABELS, strategicBiasTone } from "./research-labels";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

interface ResearchMemoHeroVerdictProps {
  doc: ResearchDocument;
  coordinates: Array<{ label: string; value: string }>;
}

export function ResearchMemoHeroVerdict({ doc, coordinates }: ResearchMemoHeroVerdictProps) {
  const t = useT();
  const anchor = doc.anchor ?? null;
  const biasTone = strategicBiasTone(anchor?.strategic_bias);

  return (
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
  );
}
