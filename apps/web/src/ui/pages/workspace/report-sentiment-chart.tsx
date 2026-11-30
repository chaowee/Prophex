import { translate } from "@/ui/lib/i18n/ui-language";
import { formatTrendLabel } from "@/ui/lib/presentation";
import type { OutputLanguage } from "@/generated/gateway-contracts";

import type { ReportRecordResponse } from "./report-client";
import { formatReportNumber } from "./report-numbers";

type DerivativesContext = NonNullable<ReportRecordResponse["derivatives_context"]>;

/** 显示层标尺：只决定零轴条的长度，数值本身照抄字段。 */
const FUNDING_BAR_SCALE = 0.0001;
const PREMIUM_BAR_SCALE = 0.0005;

type Band = { low: number; high: number };

const TOP_TRADER_NORMAL_BAND: Band = { low: 20, high: 80 };
const TAKER_FLOW_NORMAL_BAND: Band = { low: 15, high: 85 };

type SentimentRow =
  | {
      kind: "signed";
      key: string;
      label: string;
      primary: string;
      secondary: string;
      value: number | null;
      scale: number;
    }
  | {
      kind: "percentile";
      key: string;
      label: string;
      primary: string;
      secondary: string;
      percentile: number | null;
      band: Band | null;
    };

function parseNumber(raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined || raw.trim() === "") return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

function parsePercentile(raw: string | null | undefined): number | null {
  const value = parseNumber(raw);
  if (value === null) return null;
  return Math.min(100, Math.max(0, value));
}

function parseBand(context: DerivativesContext): Band | null {
  const low = parsePercentile(context.crowding_low_pct);
  const high = parsePercentile(context.crowding_high_pct);
  return low === null || high === null || low >= high ? null : { low, high };
}

/** 费率/溢价以百分数上屏；先乘 100 再走报告数值那把尺子。 */
function formatRatePercent(raw: string | null | undefined): string {
  const value = parseNumber(raw);
  if (value === null) return "--";
  const percent = value * 100;
  return `${percent > 0 ? "+" : ""}${formatReportNumber(percent)}%`;
}

function formatRatio(raw: string | null | undefined): string {
  return formatReportNumber(raw) || "--";
}

function percentileRow(
  key: string,
  label: string,
  value: string | null | undefined,
  percentile: string | null | undefined,
  band: Band | null,
  language: OutputLanguage,
): SentimentRow {
  const parsed = parsePercentile(percentile);
  return {
    kind: "percentile",
    key,
    label: translate(label, language),
    primary: formatRatio(value),
    secondary:
      parsed === null
        ? translate("分位未取到", language)
        : translate("{percentile} 分位", language, { percentile: parsed }),
    percentile: parsed,
    band,
  };
}

function buildRows(context: DerivativesContext, language: OutputLanguage): SentimentRow[] {
  const band = parseBand(context);
  const trend = formatTrendLabel(context.premium_index_trend, language);
  const fundingDelta = context.funding_rate_change_bps
    ? translate("较上期 {delta}", language, { delta: context.funding_rate_change_bps })
    : "";
  const premiumDelta = context.premium_index_24h_change_bps ? `24h ${context.premium_index_24h_change_bps}` : "";
  return [
    {
      kind: "signed",
      key: "funding",
      label: translate("资金费率", language),
      primary: formatRatePercent(context.funding_rate),
      secondary: fundingDelta,
      value: parseNumber(context.funding_rate),
      scale: FUNDING_BAR_SCALE,
    },
    {
      kind: "signed",
      key: "premium",
      label: translate("溢价指数", language),
      primary: formatRatePercent(context.premium_index),
      secondary: [trend, premiumDelta].filter(Boolean).join(" · "),
      value: parseNumber(context.premium_index),
      scale: PREMIUM_BAR_SCALE,
    },
    percentileRow(
      "global",
      "全局多空比",
      context.global_long_short_ratio,
      context.global_long_short_ratio_window_percentile,
      band,
      language,
    ),
    percentileRow(
      "top",
      "大户持仓比",
      context.top_trader_long_short_position_ratio,
      context.top_trader_long_short_position_ratio_window_percentile,
      TOP_TRADER_NORMAL_BAND,
      language,
    ),
    percentileRow(
      "taker",
      "主动买卖比(1h)",
      context.taker_buy_sell_ratio_1h,
      context.taker_buy_sell_ratio_1h_window_percentile,
      TAKER_FLOW_NORMAL_BAND,
      language,
    ),
  ];
}

function SignedTrack({ value, scale }: { value: number | null; scale: number }) {
  const magnitude = value === null ? 0 : Math.min(Math.abs(value) / scale, 1) * 50;
  const positive = (value ?? 0) >= 0;
  return (
    <svg
      className="report-sentiment__track"
      viewBox="0 0 100 6"
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect className="report-sentiment__track-base" x="0" y="2" width="100" height="2" />
      <rect className="report-sentiment__center" x="49.5" y="1" width="1" height="4" />
      {magnitude > 0 ? (
        <rect
          className={`report-sentiment__fill ${positive ? "report-sentiment__fill--up" : "report-sentiment__fill--down"}`}
          data-testid="report-sentiment-fill"
          x={positive ? 50 : 50 - magnitude}
          y="2"
          width={magnitude}
          height="2"
        />
      ) : null}
    </svg>
  );
}

function PercentileTrack({ percentile, band }: { percentile: number | null; band: Band | null }) {
  const outside = percentile !== null && band !== null && (percentile < band.low || percentile > band.high);
  return (
    <svg
      className="report-sentiment__track"
      viewBox="0 0 100 6"
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <rect className="report-sentiment__track-base" x="0" y="2" width="100" height="2" />
      {band ? (
        <rect
          className="report-sentiment__band"
          data-testid="report-sentiment-band"
          x={band.low}
          y="2"
          width={band.high - band.low}
          height="2"
        />
      ) : null}
      <rect className="report-sentiment__center" x="49.5" y="1" width="1" height="4" />
      {percentile !== null ? (
        <rect
          className={`report-sentiment__marker${outside ? " report-sentiment__marker--outside" : ""}`}
          data-testid="report-sentiment-marker"
          data-outside={outside ? "true" : undefined}
          x={Math.min(99, Math.max(0, percentile - 1))}
          y="0"
          width="2"
          height="6"
        />
      ) : null}
    </svg>
  );
}

/** 情绪读数图表：五行固定顺序；缺什么就说什么，不替字段编数。 */
export function SentimentReadings({ context, language }: { context: DerivativesContext; language: OutputLanguage }) {
  const rows = buildRows(context, language);
  return (
    <>
      <ul className="report-sentiment__rows">
        {rows.map((row) => (
          <li
            key={row.key}
            className="report-sentiment__row"
            data-testid={`report-sentiment-row-${row.key}`}
            data-percentile={row.kind === "percentile" ? (row.percentile ?? undefined) : undefined}
          >
            <span className="report-sentiment__label">{row.label}</span>
            {row.kind === "signed" ? (
              <SignedTrack scale={row.scale} value={row.value} />
            ) : (
              <PercentileTrack band={row.band} percentile={row.percentile} />
            )}
            <span className="report-sentiment__value">
              <span className="report-sentiment__value-main">{row.primary}</span>
              {row.secondary ? <span className="report-sentiment__value-sub">{row.secondary}</span> : null}
            </span>
          </li>
        ))}
      </ul>
      <p className="report-sentiment__legend">
        {translate("分位轨道 0–100，阴影为常态带，越界标警示色；费率/溢价条形按固定标尺表示正负与幅度。", language)}
      </p>
    </>
  );
}
