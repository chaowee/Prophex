import { tWarn } from "@/ui/lib/i18n/ui-language";
import { summarizeMarketDiagnosticCause, type MarketEgressSnapshot } from "@/ui/lib/market-diagnostics";
import { formatClockTime } from "@/ui/lib/presentation";
import type { MarketDataSource } from "@/generated/gateway-contracts";
import type { StreamStatus } from "@/ui/streams/market-stream-context";

const STREAM_STATUS_LABELS: Record<StreamStatus, string> = {
  // 值是 zh 键（词典给英文面）；出口统一经 tWarn。
  connected: "实时流",
  connecting: "正在连接",
  reconnecting: "正在重连",
  disconnected: "REST 补洞",
  auth_failed: "行情鉴权失败",
  stream_full: "实时流连接已满",
  rejected: "订阅被网关拒绝",
};

/** 画布状态徽章的措辞；与工具条常驻读数同源，两处的状态词不各写一份。 */
export function resolveChartStatusLabel(streamStatus: StreamStatus): string {
  return tWarn(STREAM_STATUS_LABELS[streamStatus]);
}

export interface MarketFreshnessSourceContext {
  marketUnavailable?: boolean | null;
  marketUnavailableDetail?: string | null;
  marketEgress?: MarketEgressSnapshot | null;
  symbolUnavailable?: boolean;
}

export interface MarketFreshnessPopoverContent {
  egressLabel: string | null;
  headline: string;
  guidance: string;
  updatedClockTime: string | null;
}

export interface MarketFreshnessDisplay {
  label: string;
  tooltip: string;
  attention: boolean;
  popover: MarketFreshnessPopoverContent | null;
  analysisHint: string | null;
}

/**
 * 推导顶栏新鲜度读数所依据的真实上游更新时间：
 * `cached` 快照的 `refreshed_at` 只是本机读 SQLite 的挂钟时刻，不能冒充行情更新时间；
 * 仅采用真实存在过的上游快照时间（`snapshot_at`），冷离线快照返回 `null` 只报「最近快照」。
 */
export function resolveChartFreshnessTimestamp(
  chart:
    | { data_source?: MarketDataSource; snapshot_at?: string | null; refreshed_at?: string | null }
    | null
    | undefined,
  detail: { snapshot_at?: string | null; refreshed_at?: string | null } | null | undefined,
): string | null {
  if (chart?.data_source === "cached") {
    return chart.snapshot_at ?? detail?.snapshot_at ?? null;
  }
  return chart?.snapshot_at ?? chart?.refreshed_at ?? detail?.snapshot_at ?? detail?.refreshed_at ?? null;
}

/**
 * 工具条那行**唯一常驻**的市场状态读数：连接状态 + 数据来源 + 精炼阻断成因。
 *
 * 画布不再重复叠放常驻的「快照 / 行情不可用」浮层药丸或阻断长文；所有常驻行情源结论
 * 与就地重试闭环统一收口于顶栏这一行，`tooltip` 提供完整可行动排障说明。
 */
export function resolveMarketFreshnessDisplay(
  streamStatus: StreamStatus,
  /** 「这份数据是何时读到的」（`refreshed_at`）。 */
  refreshedAt: string | null,
  dataSource: MarketDataSource | undefined,
  browsingHistory: boolean,
  awaitingFirstEvent: boolean,
  /** "K 线帧在到、但图没前进"的秒数（`null` = 没这回事）。 */
  chartStalledSeconds: number | null = null,
  context: MarketFreshnessSourceContext = {},
): MarketFreshnessDisplay {
  const parsed = refreshedAt ? new Date(refreshedAt) : null;
  const clockTime = parsed && !Number.isNaN(parsed.getTime()) ? formatClockTime(parsed) : null;
  const cause = summarizeMarketDiagnosticCause(context.marketUnavailableDetail, undefined, context.marketEgress);
  const popover: MarketFreshnessPopoverContent | null = cause
    ? {
        egressLabel: cause.egressLabel,
        headline: cause.headline,
        guidance: cause.guidance,
        updatedClockTime: clockTime,
      }
    : null;

  if (dataSource === "cached") {
    if (cause !== null) {
      const label = tWarn("最近快照 · {cause}", { cause: cause.shortLabel });
      const tooltip = clockTime
        ? tWarn("最近快照 · 更新 {time} — {detail}", { time: clockTime, detail: cause.tooltip })
        : cause.tooltip;
      return { label, tooltip, attention: true, popover, analysisHint: cause.analysisHint };
    }
    const label = clockTime ? tWarn("最近快照 · 更新 {time}", { time: clockTime }) : tWarn("最近快照");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }

  if (context.marketUnavailable === true) {
    if (cause !== null) {
      const label = tWarn("行情源不可用 · {cause}", { cause: cause.shortLabel });
      return { label, tooltip: cause.tooltip, attention: true, popover, analysisHint: cause.analysisHint };
    }
    const label = tWarn("行情源不可用");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }

  if (context.symbolUnavailable === true) {
    const label = tWarn("当前交易对实时行情暂不可用");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }

  if (streamStatus === "connected") {
    if (awaitingFirstEvent) {
      const label = tWarn("已连接 · 等待第一条推送");
      return { label, tooltip: label, attention: false, popover: null, analysisHint: null };
    }
    if (browsingHistory) {
      const label = tWarn("跟随已暂停 · 看的是历史");
      return { label, tooltip: label, attention: false, popover: null, analysisHint: null };
    }
    if (chartStalledSeconds !== null) {
      const label = tWarn("已 {seconds}s 没有新数据进图", { seconds: chartStalledSeconds });
      return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
    }
    const label = tWarn("实时");
    return { label, tooltip: label, attention: false, popover: null, analysisHint: null };
  }
  if (streamStatus === "connecting" || streamStatus === "reconnecting") {
    const label = tWarn(STREAM_STATUS_LABELS[streamStatus]);
    return { label, tooltip: label, attention: false, popover: null, analysisHint: null };
  }
  if (streamStatus === "auth_failed") {
    const label = tWarn("行情鉴权失败 · 请检查本机 token");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }
  if (streamStatus === "stream_full") {
    const label = tWarn("实时流连接已满 · 会自动重连");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }
  if (streamStatus === "rejected") {
    const label = tWarn("订阅被网关拒绝");
    return { label, tooltip: label, attention: true, popover: null, analysisHint: null };
  }
  const label = clockTime ? tWarn("REST 补洞 · 更新 {time}", { time: clockTime }) : tWarn("未连接到实时流");
  return { label, tooltip: label, attention: false, popover: null, analysisHint: null };
}

export function resolveMarketFreshness(
  streamStatus: StreamStatus,
  refreshedAt: string | null,
  dataSource: MarketDataSource | undefined,
  browsingHistory: boolean,
  awaitingFirstEvent: boolean,
  chartStalledSeconds: number | null = null,
  context?: MarketFreshnessSourceContext,
): string {
  return resolveMarketFreshnessDisplay(
    streamStatus,
    refreshedAt,
    dataSource,
    browsingHistory,
    awaitingFirstEvent,
    chartStalledSeconds,
    context,
  ).label;
}
