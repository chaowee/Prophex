import type { OutputLanguage } from "@/generated/gateway-contracts";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import type { ReportPlanOutcomeResponse } from "@/generated/gateway-response-contracts";
import { formatReportNumber, formatSignedR } from "@/ui/domains/report/report-numbers";
import { formatReportOutcomeNote, formatReportOutcomeStatus } from "./report-outcome-labels";

export type OutcomeLoadState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "ready"; outcome: ReportPlanOutcomeResponse };

function ReportOutcomeInline({ outcome, language }: { outcome: ReportPlanOutcomeResponse; language: OutputLanguage }) {
  const t = useT();
  const statusLabel = formatReportOutcomeStatus(outcome.status, language);
  const noteText = formatReportOutcomeNote(outcome.note_code, language);
  const realizedR = formatSignedR(outcome.realized_r);
  const blendedR = formatSignedR(outcome.blended_realized_r);
  const unrealizedR = formatSignedR(outcome.unrealized_r);
  const mfeR = formatSignedR(outcome.mfe_r);
  const maeR = formatSignedR(outcome.mae_r);
  const inlineParts = [
    outcome.timeframe && outcome.bars_evaluated > 0
      ? t(
          "{timeframe} · {count} 根已收盘 K 线",
          {
            timeframe: formatTimeframeLabel(outcome.timeframe, language),
            count: outcome.bars_evaluated,
          },
          outcome.bars_evaluated === 1 ? "report.closed_candles.one" : undefined,
        )
      : null,
    realizedR ? `${t("达成赔率")} ${realizedR}` : null,
    blendedR ? t("分批参考 {r}", { r: blendedR }) : null,
    unrealizedR ? `${t("浮动赔率")} ${unrealizedR}` : null,
    mfeR || maeR ? `MFE/MAE ${mfeR ?? "--"}/${maeR ?? "--"}` : null,
    (outcome.bars_evaluated === 0 || outcome.status === "data_gap") && noteText ? noteText : null,
  ].filter((part): part is string => Boolean(part));

  return (
    <div className="report-outcome-inline" data-testid="report-outcome-card" data-outcome-status={outcome.status}>
      <span className="report-outcome-inline__label">{t("实盘核验")}</span>
      <strong className="report-outcome-inline__status">{statusLabel}</strong>
      {inlineParts.length > 0 ? <span className="report-outcome-inline__meta">{inlineParts.join(" · ")}</span> : null}
    </div>
  );
}

function ReportOutcomeCard({ outcome, language }: { outcome: ReportPlanOutcomeResponse; language: OutputLanguage }) {
  const t = useT();
  const statusLabel = formatReportOutcomeStatus(outcome.status, language);
  const noteText = formatReportOutcomeNote(outcome.note_code, language);
  const realizedR = formatSignedR(outcome.realized_r);
  const blendedR = formatSignedR(outcome.blended_realized_r);
  const splitWeights = outcome.blended_split_weights?.length ? outcome.blended_split_weights.join("/") : null;
  const unrealizedR = formatSignedR(outcome.unrealized_r);
  const mfeR = formatSignedR(outcome.mfe_r);
  const maeR = formatSignedR(outcome.mae_r);

  return (
    <div className="report-outcome-block" data-testid="report-outcome-card" data-outcome-status={outcome.status}>
      <dl className="report-page__level-rows">
        <div>
          <dt>{t("实盘状态")}</dt>
          <dd>
            <strong>{statusLabel}</strong>
          </dd>
        </div>
        {outcome.timeframe && outcome.bars_evaluated > 0 ? (
          <div>
            <dt>{t("已核验根数")}</dt>
            <dd>
              {t(
                "{timeframe} · {count} 根已收盘 K 线",
                {
                  timeframe: formatTimeframeLabel(outcome.timeframe, language),
                  count: outcome.bars_evaluated,
                },
                outcome.bars_evaluated === 1 ? "report.closed_candles.one" : undefined,
              )}
            </dd>
          </div>
        ) : null}
        {outcome.entry_triggered_at ? (
          <div>
            <dt>{t("触发入场")}</dt>
            <dd>{formatTimestampOrDash(outcome.entry_triggered_at)}</dd>
          </div>
        ) : null}
        {outcome.resolved_at ? (
          <div>
            <dt>{t("终局时刻")}</dt>
            <dd>{formatTimestampOrDash(outcome.resolved_at)}</dd>
          </div>
        ) : null}
        {realizedR ? (
          <div>
            <dt>{t("达成赔率")}</dt>
            <dd>{realizedR}</dd>
          </div>
        ) : null}
        {blendedR ? (
          <div>
            <dt>{t("分批止盈参考（估算）")}</dt>
            <dd data-testid="report-outcome-blended-r">
              {splitWeights
                ? t("{r} · 按默认分批比例 {weights} 估算", { r: blendedR, weights: splitWeights })
                : t("{r} · 按默认分批比例估算", { r: blendedR })}
            </dd>
          </div>
        ) : null}
        {unrealizedR ? (
          <div>
            <dt>{t("浮动赔率")}</dt>
            <dd>
              {outcome.latest_price
                ? `${unrealizedR} · ${t("参考价 {price}", { price: formatReportNumber(outcome.latest_price) })}`
                : unrealizedR}
            </dd>
          </div>
        ) : null}
        {mfeR || maeR ? (
          <div>
            <dt>{t("最大顺/逆向（MFE / MAE）")}</dt>
            <dd>{`${mfeR ?? "--"} / ${maeR ?? "--"}`}</dd>
          </div>
        ) : null}
        {outcome.evaluated_through ? (
          <div>
            <dt>{t("核验截至")}</dt>
            <dd>{formatTimestampOrDash(outcome.evaluated_through)}</dd>
          </div>
        ) : null}
      </dl>
      {noteText ? <p className="report-page__note">{noteText}</p> : null}
    </div>
  );
}

export function ReportOutcomeSection({
  state,
  variant = "card",
  onRetry,
}: {
  state: OutcomeLoadState;
  variant?: "inline" | "card";
  onRetry?: () => void;
}) {
  const t = useT();
  const language = useUiLanguage();

  if (state.kind === "idle") return null;
  if (state.kind === "loading") {
    return (
      <p className="report-page__note" data-outcome-loading="true" data-testid="report-outcome-loading">
        {t("正在核验后续 K 线路径…")}
      </p>
    );
  }
  if (state.kind === "error") {
    return (
      <div className="report-outcome-inline" data-testid="report-outcome-error">
        <span className="report-page__note">{t("事后路径核验这次没读到。")}</span>
        {onRetry ? (
          <Button data-testid="retry-report-outcome" size="dense" variant="ghost" onClick={onRetry}>
            {t("重试")}
          </Button>
        ) : null}
      </div>
    );
  }

  const { outcome } = state;
  if (variant === "inline" && outcome.status === "not_applicable") {
    return null;
  }
  if (variant === "inline") {
    return <ReportOutcomeInline language={language} outcome={outcome} />;
  }
  return <ReportOutcomeCard language={language} outcome={outcome} />;
}
