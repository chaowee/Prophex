import { useT } from "@/ui/lib/i18n/ui-language";

import {
  CorrelationShiftSvgChart,
  OptionWallSvgChart,
  SessionFlowSvgChart,
  VolumeProfileSvgChart,
} from "./ResearchCharts";
import type {
  CrossAssetCorrelationItem,
  DeribitOptionWallSnapshot,
  ResearchEvidenceCard,
  SessionFlowSummary,
  VolumeProfileSummary,
} from "@/generated/gateway-response-contracts";

function renderEvidenceChart(card: ResearchEvidenceCard) {
  if (card.chart_type === "volume_profile") {
    return <VolumeProfileSvgChart data={card.chart_data as unknown as VolumeProfileSummary} />;
  }
  if (card.chart_type === "session_flow") {
    return <SessionFlowSvgChart data={card.chart_data as unknown as SessionFlowSummary} />;
  }
  if (card.chart_type === "correlation_shift") {
    const items = Array.isArray(card.chart_data.items) ? (card.chart_data.items as CrossAssetCorrelationItem[]) : [];
    return <CorrelationShiftSvgChart items={items} />;
  }
  if (card.chart_type === "option_wall") {
    return <OptionWallSvgChart data={card.chart_data as unknown as DeribitOptionWallSnapshot} />;
  }
  return null;
}

interface ResearchMemoEvidenceRailProps {
  cards: ResearchEvidenceCard[];
}

const UNAVAILABLE_BADGES = new Set(["region_restricted", "rate_limited", "upstream_unavailable", "error"]);

/** 研报右侧 416px 同轴物证轨：保留确定性图表与读数，外链新闻归入底部溯源，受限空源收束为底行缺口注记。 */
export function ResearchMemoEvidenceRail({ cards }: ResearchMemoEvidenceRailProps) {
  const t = useT();
  const nonWebCards = cards.filter((card) => card.kind !== "web_evidence");
  const primaryCards = nonWebCards.filter(
    (card) => !(card.kind === "market_breadth" && card.alert_badge && UNAVAILABLE_BADGES.has(card.alert_badge)),
  );
  const gapCards = nonWebCards.filter(
    (card) => card.kind === "market_breadth" && card.alert_badge && UNAVAILABLE_BADGES.has(card.alert_badge),
  );
  if (primaryCards.length === 0 && gapCards.length === 0) return null;

  return (
    <div className="research-evidence-rail" data-testid="research-evidence-rail">
      {primaryCards.map((card) => (
        <section key={card.card_id} className="research-evidence-rail__item">
          <div className="research-evidence-rail__head">
            <h4>{card.title}</h4>
          </div>
          {card.summary ? <p className="research-evidence-rail__summary">{card.summary}</p> : null}
          {renderEvidenceChart(card)}
          {card.facts.length > 0 ? (
            <ul className="research-fact-list">
              {card.facts.slice(0, 6).map((fact) => (
                <li key={fact}>{fact}</li>
              ))}
            </ul>
          ) : null}
        </section>
      ))}
      {gapCards.length > 0 ? (
        <p className="research-evidence-rail__gap">
          {t("数据缺口：{items}", {
            items: gapCards
              .map((card) => t("{title}（{summary}）", { title: card.title, summary: card.summary }))
              .join(" · "),
          })}
        </p>
      ) : null}
    </div>
  );
}
