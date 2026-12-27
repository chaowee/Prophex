import type { OutputLanguage } from "@/generated/gateway-contracts";
import { translate } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";

import type { PriceLadderItemResponse, ReportDigestSections } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import {
  formatAlignmentSide,
  formatAlignmentVsMain,
  formatDepartureClose,
  formatDepartureRetestOutcome,
  formatEmaTopology,
  formatReferenceAlignment,
  formatSegmentLocation,
} from "./report-quality-labels";
import { volumeProfileRows } from "./report-structure-labels";

export type LevelRow = { label: string; value: string };
type AlignmentRow = { timeframe: string; topology: string; vsMain: string };
export type AlignmentGroup = { side: "higher" | "lower"; label: string; summary: string; rows: AlignmentRow[] };

/**
 * 箱体结构 → 行：一行一个测度，参考周期位置单独成组。
 */
export function segmentContextRows(
  segment: ReportRecordResponse["segment_context"],
  language: OutputLanguage,
): {
  rows: LevelRow[];
  referenceRows: LevelRow[];
} {
  if (!segment) return { rows: [], referenceRows: [] };
  const box = segment.box;
  const departure = segment.departure;
  if (!box && segment.location === "unknown" && !departure && segment.reference_positions.length === 0) {
    return { rows: [], referenceRows: [] };
  }
  const rows: LevelRow[] = [];
  if (box) {
    rows.push({
      label: translate("箱体", language),
      value: box.lower && box.upper ? formatReportRange(`${box.lower} - ${box.upper}`) : "--",
    });
    rows.push({
      label: translate("宽度", language),
      value: box.width_atr ? `${formatReportNumber(box.width_atr)} ATR` : "--",
    });
    rows.push({
      label: translate("触碰", language),
      value:
        box.touches != null
          ? translate(
              "{count} 次",
              language,
              { count: box.touches },
              box.touches === 1 ? "report.times.one" : undefined,
            )
          : "--",
    });
  }
  rows.push({ label: translate("位置", language), value: formatSegmentLocation(segment.location, language) });
  if (departure) {
    rows.push({
      label: translate("离开箱体", language),
      value: `${formatDirectionLabel(departure.direction, language)} · ${translate(
        "{count} 根前",
        language,
        { count: departure.bars },
        departure.bars === 1 ? "report.bars_ago.one" : undefined,
      )}`,
    });
    rows.push({
      label: translate("幅度", language),
      value: `${departure.atr_multiple ? `${formatReportNumber(departure.atr_multiple)} ATR` : "--"} · ${formatDepartureClose(
        departure.close_beyond,
        language,
      )}`,
    });
    rows.push({
      label: translate("回抽", language),
      value: `${formatDepartureRetestOutcome(departure.retest, language)}${
        departure.retest_bars != null
          ? ` · ${translate(
              "{count} 根前",
              language,
              { count: departure.retest_bars },
              departure.retest_bars === 1 ? "report.bars_ago.one" : undefined,
            )}`
          : ""
      }`,
    });
  }
  const referenceRows = segment.reference_positions.map((item) => ({
    label: formatTimeframeLabel(item.timeframe, language),
    value: formatSegmentLocation(item.location, language),
  }));
  return { rows, referenceRows };
}

/** 多周期读数：每档拆成三列，不拼复合串。 */
export function timeframeAlignmentCells(
  alignment: ReportRecordResponse["timeframe_alignment"],
  language: OutputLanguage,
): AlignmentGroup[] {
  if (!alignment) return [];
  return (["higher", "lower"] as const)
    .map((side) => ({
      side,
      label: formatAlignmentSide(side, language) ?? side,
      summary: formatReferenceAlignment(alignment[side].alignment, language),
      rows: alignment[side].detail.map((item) => ({
        timeframe: formatTimeframeLabel(item.timeframe, language),
        topology: formatEmaTopology(item.ema_topology, language),
        vsMain: formatAlignmentVsMain(item.alignment_vs_main, language),
      })),
    }))
    .filter((group) => group.rows.length > 0);
}

/** 情绪数据的主出口是正文的 `SentimentReadings`；右栏技术读数只留价格/结构。 */
export function signalReadings(signals: ReportRecordResponse["signal_events"]) {
  return (signals ?? []).filter((event) => event.category !== "sentiment");
}

export function hasReadingsData(
  segment: ReportRecordResponse["segment_context"],
  timeframeAlignment: ReportRecordResponse["timeframe_alignment"],
  signals: ReportRecordResponse["signal_events"],
  language: OutputLanguage,
): boolean {
  const segmentData = segmentContextRows(segment, language);
  return (
    segmentData.rows.length > 0 ||
    segmentData.referenceRows.length > 0 ||
    volumeProfileRows(segment, language).length > 0 ||
    timeframeAlignmentCells(timeframeAlignment, language).length > 0 ||
    signalReadings(signals).length > 0
  );
}

export function severityCounts(issues: ReportRecordResponse["quality_issues"]): { total: number; warning: number } {
  const list = issues ?? [];
  return {
    total: list.length,
    warning: list.filter((issue) => issue.severity === "warning" || issue.severity === "error").length,
  };
}

function hasNonEmptyLines(value: string[] | string | null | undefined): boolean {
  return (Array.isArray(value) ? value : [value]).some((line) => typeof line === "string" && line.trim().length > 0);
}

export function hasReportNarrativeContent({
  digest,
  comparisonFallback,
  hasBackground,
  hasDataGapExtra,
  hasReference,
  hasHistory,
}: {
  digest: ReportDigestSections | null | undefined;
  comparisonFallback?: string | null;
  hasBackground: boolean;
  hasDataGapExtra: boolean;
  hasReference: boolean;
  hasHistory: boolean;
}): boolean {
  if (
    hasNonEmptyLines(digest?.market_structure) ||
    hasNonEmptyLines(digest?.flow_and_positioning) ||
    hasNonEmptyLines(digest?.ic_verdict) ||
    hasNonEmptyLines(digest?.execution_and_risk) ||
    hasBackground ||
    hasDataGapExtra
  ) {
    return true;
  }
  return Boolean(
    hasReference &&
    (hasNonEmptyLines(digest?.historical_comparison_summary) || Boolean(comparisonFallback?.trim()) || hasHistory),
  );
}

export function hasReportDataRailContent({
  priceLadder,
  segment,
  timeframeAlignment,
  signals,
  quality,
  issues,
  language,
}: {
  priceLadder?: PriceLadderItemResponse[];
  segment?: ReportRecordResponse["segment_context"];
  timeframeAlignment?: ReportRecordResponse["timeframe_alignment"];
  signals: ReportRecordResponse["signal_events"];
  quality?: ReportRecordResponse["quality_score"];
  issues: ReportRecordResponse["quality_issues"];
  language: OutputLanguage;
}): boolean {
  return Boolean(
    priceLadder?.length ||
    hasReadingsData(segment ?? null, timeframeAlignment ?? null, signals, language) ||
    quality ||
    severityCounts(issues).total > 0,
  );
}
