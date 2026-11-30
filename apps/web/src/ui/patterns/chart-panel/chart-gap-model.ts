import type { OutputLanguage, WindowGapReason } from "@/generated/gateway-contracts";
import type { ChartGapRun, GapDeclarationState } from "./chart-types";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";

type GapReasonGroupKey = WindowGapReason | Extract<GapDeclarationState, "undeclared" | "unverified">;

export interface ChartGapGroupItem {
  key: string;
  range: string;
  countLabel: string;
}

export interface ChartGapGroup {
  reasonKey: GapReasonGroupKey;
  heading: string;
  items: ChartGapGroupItem[];
}

function pad2(value: string): string {
  return value.length >= 2 ? value : `0${value}`;
}

function formatGapEdge(iso: string, timezone: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return iso;
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at);
  const value = (type: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === type)?.value ?? "";
  return `${pad2(value("month"))}-${pad2(value("day"))} ${pad2(value("hour"))}:${pad2(value("minute"))}`;
}

const REASON_HEADINGS: Record<WindowGapReason, (sourceUnavailable: boolean, language: OutputLanguage) => string> = {
  pending_fill: (sourceUnavailable, language) =>
    sourceUnavailable
      ? translate("待实时行情恢复后自动补齐", language)
      : translate("正在自动回补，补齐后会自动接回", language),
  outside_auto_fill: (_sourceUnavailable, language) =>
    translate("不在自动补数范围，可在「设置 › 行情数据」下载", language),
  beyond_upstream: (_sourceUnavailable, language) => translate("早于上游最早的一根 K 线，该区间无历史数据", language),
  upstream_empty: (_sourceUnavailable, language) => translate("上游确认该区间没有 K 线", language),
};

function headingFor(run: ChartGapRun, sourceUnavailable: boolean, language: OutputLanguage): string {
  if (run.declaration === "declared") {
    return REASON_HEADINGS[run.reason](sourceUnavailable, language);
  }
  return run.declaration === "undeclared"
    ? translate("这段缺口没有原因声明", language)
    : translate("窗口内存在缺失区间", language);
}

function groupKeyOf(run: ChartGapRun): GapReasonGroupKey {
  return run.declaration === "declared" ? run.reason : run.declaration;
}

function rangeOf(run: ChartGapRun, timezone: string): string {
  const start = formatGapEdge(run.start, timezone);
  if (run.missing <= 1 || run.intervalMs <= 0) return start;
  const endMs = Date.parse(run.start) + (run.missing - 1) * run.intervalMs;
  return `${start} → ${formatGapEdge(new Date(endMs).toISOString(), timezone)}`;
}

/** 控制栏胶囊摘要：按**物理段**计数（同一段按理由切开的 run 不重复算段）。 */
export function summarizeChartGaps(runs: readonly ChartGapRun[], language = currentUiLanguage()): string {
  const total = runs.reduce((sum, run) => sum + run.missing, 0);
  const segments = new Set(runs.map((run) => run.segmentId)).size;
  if (segments <= 1) {
    return translate("缺 {count} 根", language, { count: total });
  }
  return translate("缺 {segments} 段 · {count} 根", language, { segments, count: total });
}

/** 按理由/声明状态归并分组，同一句解释只念一遍，下方列对齐的游程清单。 */
export function groupChartGaps(
  runs: readonly ChartGapRun[],
  sourceUnavailable: boolean,
  language = currentUiLanguage(),
  timezone = "Asia/Shanghai",
): ChartGapGroup[] {
  const byReason = new Map<GapReasonGroupKey, ChartGapGroup>();
  for (const run of runs) {
    const reasonKey = groupKeyOf(run);
    let group = byReason.get(reasonKey);
    if (!group) {
      group = {
        reasonKey,
        heading: headingFor(run, sourceUnavailable, language),
        items: [],
      };
      byReason.set(reasonKey, group);
    }
    group.items.push({
      key: `${run.segmentId}|${run.start}|${run.missing}|${run.reason ?? run.declaration}`,
      range: rangeOf(run, timezone),
      countLabel: translate("{count} 根", language, { count: run.missing }),
    });
  }
  return [...byReason.values()];
}
