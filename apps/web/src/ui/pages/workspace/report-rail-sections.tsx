import { Fragment, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatSignalIndicator, formatSignalStrength } from "@/ui/lib/presentation";

import { LevelRows } from "./report-level-rows";
import { ReportOutcomeSection, type OutcomeLoadState } from "./ReportOutcomeSection";
import { SelectedPlanBlock } from "./report-plan-block";
import { ReportPositionSection } from "./report-position-section";
import { ReportPriceLadder } from "./ReportPriceLadder";
import type {
  PriceLadderItemResponse,
  ReportPositionResult,
  StructuredLevels,
} from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { ExecutionPlans } from "@/generated/gateway-response-contracts";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { formatIssueLocation } from "./report-quality-labels";
import {
  type AlignmentGroup,
  hasReadingsData,
  type LevelRow,
  segmentContextRows,
  severityCounts,
  signalReadings,
  timeframeAlignmentCells,
} from "./report-rail-model";
import { SignalMeter } from "./report-signal-sections";
import { volumeProfileRows } from "./report-structure-labels";

/** 无执行方案时的关键价位回退：只读 structured_levels，不冒充方向方案。 */
export function KeyLevelsFallback({ levels }: { levels: StructuredLevels | null | undefined }) {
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
    <div className="report-page__readings-grid">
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
    </div>
  );
}

function qualitySummaryKey(total: number, warning: number): string | undefined {
  if (total === 1 && warning === 1) return "report.quality_issues_summary.one_one";
  if (total === 1) return "report.quality_issues_summary.one_other";
  if (warning === 1) return "report.quality_issues_summary.other_one";
  return undefined;
}

/** 质量分段展示总分、审计条数，并将严重/警告级审计项直接在右栏亮出；完整列表与三个维度仍在底部明细。 */
function QualityBlock({
  quality,
  counts,
  issues,
  contentLanguage,
}: {
  quality: ReportRecordResponse["quality_score"] | undefined;
  counts: { total: number; warning: number };
  issues: ReportRecordResponse["quality_issues"];
  contentLanguage?: OutputLanguage;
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
          {t(
            "审计问题 {total} 条 · 警告 {warning} 条（明细里逐条看）",
            {
              total: counts.total,
              warning: counts.warning,
            },
            qualitySummaryKey(counts.total, counts.warning),
          )}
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
                  <span className="report-rail__quality-detail" lang={contentLanguage}>
                    {issue.detail}
                  </span>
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
 * 报告右侧辅助轨：按发丝线分段依次展示空间价位尺、紧凑盘面读数与质量边界。
 * 当整页顶层已承载执行票据时，通过 `showExecutionPlan={false}` 避免重复渲染同一张方案卡。
 */
export function ReportDataRail({
  plans,
  levels,
  priceLadder,
  signals,
  quality,
  issues,
  position,
  segment,
  timeframeAlignment,
  livePrice,
  livePriceAt,
  outcomeState,
  symbol,
  reportId,
  timeframe,
  contentLanguage,
  showExecutionPlan = true,
}: {
  plans?: ExecutionPlans | null | undefined;
  levels?: StructuredLevels | null | undefined;
  priceLadder?: PriceLadderItemResponse[];
  signals: ReportRecordResponse["signal_events"];
  quality: ReportRecordResponse["quality_score"] | undefined;
  issues: ReportRecordResponse["quality_issues"];
  position?: ReportPositionResult | null;
  segment?: ReportRecordResponse["segment_context"];
  timeframeAlignment?: ReportRecordResponse["timeframe_alignment"];
  livePrice?: string | null;
  livePriceAt?: string | null;
  outcomeState?: OutcomeLoadState;
  symbol?: string;
  reportId?: string;
  timeframe?: string | null;
  contentLanguage?: OutputLanguage;
  showExecutionPlan?: boolean;
}) {
  const t = useT();
  const language = useUiLanguage();
  const counts = severityCounts(issues);
  const hasPlans = Boolean(plans && (plans.long_plan || plans.short_plan || plans.candidates?.length));
  const hasLevels = Boolean(levels?.observation_zone || levels?.invalidation_level);
  const hasReadings = hasReadingsData(segment ?? null, timeframeAlignment ?? null, signals, language);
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
      node: (
        <ReadingsBlock segment={segment ?? null} signals={signals} timeframeAlignment={timeframeAlignment ?? null} />
      ),
    });
  }
  if (quality || counts.total > 0) {
    blocks.push({
      title: t("质量与边界"),
      node: <QualityBlock contentLanguage={contentLanguage} counts={counts} issues={issues} quality={quality} />,
    });
  }
  if (blocks.length === 0) return null;
  return (
    <>
      {blocks.map((block) => (
        <section key={block.title} className="report-page__rail-section" aria-label={block.title}>
          <h4>{block.title}</h4>
          {block.node}
        </section>
      ))}
    </>
  );
}
