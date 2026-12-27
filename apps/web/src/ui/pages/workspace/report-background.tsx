import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import {
  SENTIMENT_STATE_KINDS,
  formatSentimentStateKind,
  formatSentimentStateValue,
  formatSpotPerpFlowState,
} from "@/ui/lib/report-state-labels";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatReportNumber } from "@/ui/domains/report/report-numbers";
import { SentimentReadings } from "./report-sentiment-chart";

function formatCoinOiSummary(derivatives: NonNullable<ReportRecordResponse["derivatives_context"]>): string | null {
  const horizons = derivatives.coin_open_interest_horizons;
  const parts: string[] = [];
  if (horizons?.["1h"]) parts.push(`1h ${horizons["1h"]}`);
  if (horizons?.["4h"]) parts.push(`4h ${horizons["4h"]}`);
  if (parts.length > 0) return parts.join(" · ");
  return derivatives.coin_open_interest_change_pct ?? null;
}

/** 情绪与背景：读数五行图表 + 状态四格 + 期现/币本位补充读数；数据完整性降为脚注。 */
export function ReportBackground({ report }: { report: ReportRecordResponse }) {
  const t = useT();
  const language = useUiLanguage();
  const derivatives = report.derivatives_context;
  if (!derivatives) return null;
  const crowding = report.sentiment_states?.crowding_state;
  const crowded = crowding === "crowded_longs" || crowding === "crowded_shorts";
  const coinOiSummary = formatCoinOiSummary(derivatives);
  const spotPerp = derivatives.spot_perp_context?.spot_available ? derivatives.spot_perp_context : null;
  const spotVolRatio = spotPerp?.spot_to_perp_volume_ratio
    ? formatReportNumber(spotPerp.spot_to_perp_volume_ratio)
    : null;
  const extraCount = (coinOiSummary ? 1 : 0) + (spotPerp ? 1 : 0);
  const statesClass =
    SENTIMENT_STATE_KINDS.length + extraCount >= 5
      ? "report-background__states report-background__states--six"
      : "report-background__states";
  return (
    <div className="report-background" aria-label={t("情绪与背景读数")}>
      <section className="report-background__group">
        <h4>{t("读数")}</h4>
        <SentimentReadings context={derivatives} language={language} />
      </section>
      <section className="report-background__group">
        <h4>{t("状态")}</h4>
        <dl className={statesClass}>
          {SENTIMENT_STATE_KINDS.map((kind) => {
            const value = report.sentiment_states
              ? formatSentimentStateValue(kind, report.sentiment_states[kind], language)
              : report.degraded_stages?.includes("sentiment")
                ? t("未覆盖")
                : t("未判定");
            const risk = kind === "crowding_state" && crowded;
            return (
              <div key={kind} className={risk ? "report-background__row--risk" : undefined}>
                <dt>{formatSentimentStateKind(kind, language)}</dt>
                <dd data-testid={`report-sentiment-state-${kind}`}>{value}</dd>
              </div>
            );
          })}
          {coinOiSummary ? (
            <div>
              <dt>{t("币本位持仓变化")}</dt>
              <dd data-testid="report-sentiment-coin-oi">{coinOiSummary}</dd>
            </div>
          ) : null}
          {spotPerp ? (
            <div
              className={
                spotPerp.flow_divergence_state === "perp_leverage_buy" ||
                spotPerp.flow_divergence_state === "perp_leverage_sell"
                  ? "report-background__row--risk"
                  : undefined
              }
            >
              <dt>{t("期现订单流")}</dt>
              <dd data-testid="report-sentiment-spot-perp">
                {[
                  formatSpotPerpFlowState(spotPerp.flow_divergence_state, language),
                  spotVolRatio ? t("现/期量比 {ratio}", { ratio: spotVolRatio }) : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </dd>
            </div>
          ) : null}
        </dl>
      </section>
      {derivatives.sentiment_collection_status !== "complete" ? (
        <p className="report-background__note report-background__note--warn">
          {derivatives.sentiment_collection_status === "partial" ? t("情绪数据不完整") : t("情绪数据不可用")}
        </p>
      ) : null}
    </div>
  );
}
