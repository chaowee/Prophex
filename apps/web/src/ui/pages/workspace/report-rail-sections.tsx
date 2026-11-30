import { Fragment, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";

import { translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import {
  formatDirectionLabel,
  formatSignalIndicator,
  formatSignalStrength,
  formatTimeframeLabel,
} from "@/ui/lib/presentation";

import { LevelRows } from "./report-level-rows";
import { ReportOutcomeSection, type OutcomeLoadState } from "./ReportOutcomeSection";
import { SelectedPlanBlock } from "./report-plan-block";
import { ReportPositionSection } from "./report-position-section";
import { ReportPriceLadder } from "./ReportPriceLadder";
import type {
  PriceLadderItemResponse,
  ReportExecutionPlans,
  ReportPositionResult,
  ReportRecordResponse,
} from "./report-client";
import { formatReportNumber, formatReportRange } from "./report-numbers";
import {
  formatAlignmentSide,
  formatAlignmentVsMain,
  formatDepartureClose,
  formatDepartureRetestOutcome,
  formatEmaTopology,
  formatIssueLocation,
  formatReferenceAlignment,
  formatSegmentLocation,
} from "./report-quality-labels";
import { SignalMeter } from "./report-signal-sections";
import { volumeProfileRows } from "./report-structure-labels";

type LevelRow = { label: string; value: string };

/** 无执行方案时的关键价位回退：只读 structured_levels，不冒充方向方案。 */
export function KeyLevelsFallback({ levels }: { levels: Record<string, string | null> | null | undefined }) {
  const t = useT();
  const rows: LevelRow[] = [];
  if (levels?.observation_zone) {
    rows.push({ label: t("观察区"), value: formatReportRange(levels.observation_zone) });
  }
  if (levels?.invalidation_level) {
    rows.push({ label: t("失效位"), value: formatReportNumber(levels.invalidation_level) });
  }
  if (rows.length === 0) return null;
  return <LevelRows rows={rows} />;
}

/**
 * 箱体结构 → 行：一行一个测度，不再把箱体/宽度/触碰、离开/幅度/收盘
 * 拼成一句长值。参考周期位置单独成组，由调用方加小标题。
 */
function segmentContextRows(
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
      value: box.touches != null ? translate("{count} 次", language, { count: box.touches }) : "--",
    });
  }
  rows.push({ label: translate("位置", language), value: formatSegmentLocation(segment.location, language) });
  if (departure) {
    rows.push({
      label: translate("离开箱体", language),
      value: `${formatDirectionLabel(departure.direction, language)} · ${translate("{count} 根前", language, {
        count: departure.bars,
      })}`,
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
          ? ` · ${translate("{count} 根前", language, { count: departure.retest_bars })}`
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

type AlignmentRow = { timeframe: string; topology: string; vsMain: string };
type AlignmentGroup = { side: "higher" | "lower"; label: string; summary: string; rows: AlignmentRow[] };

/** 多周期读数：每档拆成三列，不再写 `（空头·中性）` 复合串。 */
function timeframeAlignmentCells(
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

function AlignmentTable({ groups }: { groups: AlignmentGroup[] }) {
  const t = useT();
  return (
    <table className="report-page__rail-table">
      <thead>
        <tr>
          <th>{t("周期")}</th>
          <th>{t("EMA 排列")}</th>
          <th>{t("相对主周期")}</th>
        </tr>
      </thead>
      <tbody>
        {groups.map((group) => (
          <Fragment key={group.side}>
            <tr className="report-page__rail-table-group">
              <th colSpan={3}>{`${group.label} · ${group.summary}`}</th>
            </tr>
            {group.rows.map((row) => (
              <tr key={`${group.side}-${row.timeframe}`}>
                <td>{row.timeframe}</td>
                <td>{row.topology}</td>
                <td>{row.vsMain}</td>
              </tr>
            ))}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}

/** 右栏能放下的读数条数：按强度从强到弱取前 8 条，其余留在左栏明细里。 */
const RAIL_READING_LIMIT = 8;
const STRENGTH_RANK: Record<string, number> = { strong: 0, moderate: 1, weak: 2 };

/** 情绪数据的主出口是正文的 `SentimentReadings`；右栏技术读数只留价格/结构。 */
function signalReadings(signals: ReportRecordResponse["signal_events"]) {
  return (signals ?? []).filter((event) => event.category !== "sentiment");
}

/** 技术读数：方向词 + 2px 条；数值列同时承载强度，空列不再出现。 */
function KeyReadingsBlock({ signals }: { signals: ReportRecordResponse["signal_events"] }) {
  const language = useUiLanguage();
  if (!signals?.length) return null;
  const ranked = [...signals]
    .sort((left, right) => (STRENGTH_RANK[left.strength ?? ""] ?? 3) - (STRENGTH_RANK[right.strength ?? ""] ?? 3))
    .slice(0, RAIL_READING_LIMIT);
  return (
    <ul className="report-page__readings">
      {ranked.map((event) => {
        const strength = formatSignalStrength(event.strength, language);
        const value = event.value ? formatReportNumber(event.value) : null;
        return (
          <li key={event.indicator}>
            <span className="report-page__reading-name">{formatSignalIndicator(event.indicator, language)}</span>
            <SignalMeter direction={event.direction} strength={event.strength} />
            <span className="report-page__reading-value">{value ? `${strength} · ${value}` : strength}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** 盘面读数：箱体结构 / 多周期 / 技术读数三个子组，只在有数据时出现。 */
function ReadingsBlock({
  segment,
  timeframeAlignment,
  signals,
}: {
  segment: ReportRecordResponse["segment_context"];
  timeframeAlignment: ReportRecordResponse["timeframe_alignment"];
  signals: ReportRecordResponse["signal_events"];
}) {
  const t = useT();
  const language = useUiLanguage();
  const groups: Array<{ title: string; node: ReactNode }> = [];
  const segmentData = segmentContextRows(segment, language);
  if (segmentData.rows.length > 0 || segmentData.referenceRows.length > 0) {
    groups.push({
      title: t("箱体结构"),
      node: (
        <>
          {segmentData.rows.length > 0 ? <LevelRows rows={segmentData.rows} /> : null}
          {segmentData.referenceRows.length > 0 ? (
            <>
              <p className="report-page__level-caption">{t("参考周期位置")}</p>
              <LevelRows rows={segmentData.referenceRows} />
            </>
          ) : null}
        </>
      ),
    });
  }
  const volumeRows = volumeProfileRows(segment, language);
  if (volumeRows.length > 0) {
    groups.push({ title: t("筹码分布"), node: <LevelRows rows={volumeRows} /> });
  }
  const alignment = timeframeAlignmentCells(timeframeAlignment, language);
  if (alignment.length > 0) {
    groups.push({ title: t("多周期读数"), node: <AlignmentTable groups={alignment} /> });
  }
  const readingSignals = signalReadings(signals);
  const signalBlock = readingSignals.length ? <KeyReadingsBlock signals={readingSignals} /> : null;
  if (signalBlock) groups.push({ title: t("技术读数"), node: signalBlock });
  if (groups.length === 0) return null;
  return (
    <>
      {groups.map((group, index) => (
        <div
          key={group.title}
          className={
            index === 0 ? "report-page__rail-group" : "report-page__rail-group report-page__rail-group--divided"
          }
        >
          <h5>{group.title}</h5>
          {group.node}
        </div>
      ))}
    </>
  );
}

function hasReadingsData(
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

function severityCounts(issues: ReportRecordResponse["quality_issues"]): { total: number; warning: number } {
  const list = issues ?? [];
  return {
    total: list.length,
    warning: list.filter((issue) => issue.severity === "warning" || issue.severity === "error").length,
  };
}

/** 质量卡展示总分、审计条数，并将严重/警告级审计项直接在右栏亮出；完整列表与三个维度仍在左栏明细。 */
function QualityBlock({
  quality,
  counts,
  issues,
}: {
  quality: ReportRecordResponse["quality_score"] | undefined;
  counts: { total: number; warning: number };
  issues: ReportRecordResponse["quality_issues"];
}) {
  const t = useT();
  const language = useUiLanguage();
  const prominentIssues = (issues ?? []).filter((issue) => issue.severity === "error" || issue.severity === "warning");
  return (
    <div className="report-page__quality-summary">
      {quality ? (
        <div className="report-page__quality-score">
          <span className="report-page__quality-label">{t("质量分")}</span>
          <strong>{quality.overall}</strong>
          <span className="report-page__note">{t("评估器自评")}</span>
        </div>
      ) : null}
      {counts.total > 0 ? (
        <p className="report-page__note">
          {t("审计问题 {total} 条 · 警告 {warning} 条（明细里逐条看）", {
            total: counts.total,
            warning: counts.warning,
          })}
        </p>
      ) : null}
      {prominentIssues.length > 0 ? (
        <details className="report-page__quality-fold">
          <summary className="report-fold-summary">
            <ChevronRight aria-hidden="true" className="report-fold-chevron" size={12} strokeWidth={2} />
            <span>{t("展开告警摘要（{count}）", { count: prominentIssues.length })}</span>
          </summary>
          <ul className="report-page__quality-warnings" data-testid="report-quality-warnings">
            {prominentIssues.map((issue, index) => {
              const location = formatIssueLocation(issue.location, language);
              const severityLabel = issue.severity === "error" ? t("严重") : t("警告");
              const itemClass =
                issue.severity === "error"
                  ? "report-rail__quality-issue report-rail__quality-issue--error"
                  : "report-rail__quality-issue";
              return (
                <li key={`${issue.type}-${issue.location ?? ""}-${index}`} className={itemClass}>
                  <div className="report-rail__quality-head">
                    <span className="report-rail__quality-severity">{severityLabel}</span>
                    {location ? <span className="report-rail__quality-location">{location}</span> : null}
                  </div>
                  <span className="report-rail__quality-detail">{issue.detail}</span>
                </li>
              );
            })}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

/**
 * 报告右侧辅助轨：优先展示空间价位尺，其次是紧凑盘面读数与质量边界。
 * 当整页顶层已承载执行票据时，通过 `showExecutionPlan={false}` 避免重复渲染同一张方案卡。
 */
export function ReportDataRail({
  plans,
  levels,
  priceLadder,
  signals,
  quality,
  issues,
  hasPosition,
  position,
  segment,
  timeframeAlignment,
  livePrice,
  livePriceAt,
  outcomeState,
  symbol,
  reportId,
  timeframe,
  showExecutionPlan = true,
}: {
  plans?: ReportExecutionPlans | null | undefined;
  levels?: Record<string, string | null> | null | undefined;
  priceLadder?: PriceLadderItemResponse[];
  signals: ReportRecordResponse["signal_events"];
  quality: ReportRecordResponse["quality_score"] | undefined;
  issues: ReportRecordResponse["quality_issues"];
  hasPosition?: boolean;
  position?: ReportPositionResult | null;
  segment?: ReportRecordResponse["segment_context"];
  timeframeAlignment?: ReportRecordResponse["timeframe_alignment"];
  livePrice?: string | null;
  livePriceAt?: string | null;
  outcomeState?: OutcomeLoadState;
  symbol?: string;
  reportId?: string;
  timeframe?: string | null;
  showExecutionPlan?: boolean;
}) {
  const t = useT();
  const language = useUiLanguage();
  const counts = severityCounts(issues);
  const hasPlans = Boolean(plans && (plans.long_plan || plans.short_plan || plans.candidates?.length));
  const hasLevels = Boolean(levels?.observation_zone || levels?.invalidation_level);
  const hasReadings = hasReadingsData(segment, timeframeAlignment, signals, language);
  const blocks: Array<{ title: string; node: ReactNode }> = [];
  if (priceLadder?.length) {
    blocks.push({
      title: t("空间价位尺"),
      node: <ReportPriceLadder ladder={priceLadder} />,
    });
  }
  if (showExecutionPlan) {
    if (hasPlans && plans) {
      blocks.push({
        title: t("执行方案"),
        node: (
          <SelectedPlanBlock
            hasPosition={Boolean(hasPosition || position)}
            levels={levels}
            livePrice={livePrice}
            livePriceAt={livePriceAt}
            plans={plans}
            position={position}
            reportId={reportId}
            symbol={symbol}
            timeframe={timeframe}
          />
        ),
      });
      if (outcomeState && outcomeState.kind !== "idle") {
        blocks.push({
          title: t("方案实盘核验"),
          node: <ReportOutcomeSection state={outcomeState} />,
        });
      }
    } else {
      if (hasLevels) {
        blocks.push({ title: t("关键价位"), node: <KeyLevelsFallback levels={levels} /> });
      }
      if (position) {
        blocks.push({ title: t("仓位换算"), node: <ReportPositionSection position={position} /> });
      }
    }
  }
  if (hasReadings) {
    blocks.push({
      title: t("盘面读数"),
      node: <ReadingsBlock segment={segment} signals={signals} timeframeAlignment={timeframeAlignment} />,
    });
  }
  if (quality || counts.total > 0) {
    blocks.push({
      title: t("质量与边界"),
      node: <QualityBlock counts={counts} issues={issues} quality={quality} />,
    });
  }
  if (blocks.length === 0) return null;
  return (
    <>
      {blocks.map((block) => (
        <section key={block.title} className="report-page__rail-card" aria-label={block.title}>
          <h4>{block.title}</h4>
          {block.node}
        </section>
      ))}
    </>
  );
}
