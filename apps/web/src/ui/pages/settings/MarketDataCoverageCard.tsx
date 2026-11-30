import { ChevronRight } from "lucide-react";

import { currentUiLanguage, joinList, tWarn, useT } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import type { MarketDataCoverageEntryResponse, MarketDataCoverageResponse } from "./market-data-client";
import { formatBytes } from "./market-data-format";
import { formatCount } from "./settings-page-utils";
import type { EarliestProbeBatch } from "./use-market-data-earliest-probe";

/**
 * 一个自选交易对的覆盖卡：一行摘要 + 明细（异常优先），加一枚「重探上游起点」。
 *
 * 界面上的每一句话都要能被后端数据兑现：
 * - `file_bytes = null` 说「还没有库文件」，不说「0 B」（"还没下过"不是"0 字节"）；
 * - `missing_bars = null` 说「缺口无法判定」，不说「缺 0 根」（0 是一个结论）；
 * - `window_depth = null` 同理：不说「分析窗口够用」——无法判定不是结论；
 * - 上游边界与库起点是两个问题，后者不许冒充前者（六种情形见 `coverageUpstreamCopy`）。
 *
 * 覆盖列表异常优先：摘要只给"有话说"的事实（未知单独计数、缺口给根数合计），
 * 明细只列异常周期（尚未下载/无法判定在前、够不上分析窗口次之、缺口按根数降序），
 * 健康周期聚合成「账上完整：…」——聚合不吞未知，逐行秒级时间戳这类噪音不再平权占用版面。
 * 「够不上分析窗口」自成一段：它说的是"这次分析够不够用"，与"这一段下全了没有"
 * 是两个问题——1w 这种周期可以"账上不缺"却永远够不上 600 根的窗口，它必须现形。
 *
 * 从 `MarketDataModal` 拆出来是行数预算（500 行的 100.4%）：卡片与它的文案助手自成一块，
 * 弹窗那一层只剩"读覆盖 / 选深度 / 看进度"三件事。
 */

const DAILY_TIMEFRAMES = new Set(["1d", "3d", "1w"]);

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/** 覆盖日期的精度随周期走：天级只到日、分钟级到分——逐行秒级时间戳是把列表变成墙的那类噪音。 */
function formatCoverageDate(epochMs: number, timeframe: string): string {
  const date = new Date(epochMs);
  // 形状与共用时间戳同族；精度仍随周期走。
  const day = `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
  return DAILY_TIMEFRAMES.has(timeframe) ? day : `${day} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function fileBytesCopy(fileBytes: number | null): string {
  return fileBytes === null ? tWarn("还没有库文件") : tWarn("库文件 {size}", { size: formatBytes(fileBytes) });
}

function coverageSpanCopy(entry: MarketDataCoverageEntryResponse): string {
  if (entry.covered_from === null || entry.covered_to === null) return tWarn("尚未下载");
  const span = `${formatCoverageDate(entry.covered_from, entry.timeframe)} → ${formatCoverageDate(
    entry.covered_to,
    entry.timeframe,
  )}`;
  const missing =
    entry.missing_bars === null
      ? tWarn("缺口无法判定")
      : tWarn("缺 {count} 根", { count: formatCount(entry.missing_bars) });
  return tWarn("{span} · {missing}", { span, missing });
}

/** 够不上分析窗口（上游起点之外的部分）；已核实空段单列，不混进"可补"的这条结论。 */
function isWindowCapped(entry: MarketDataCoverageEntryResponse): boolean {
  const depth = entry.window_depth;
  if (entry.covered_from === null || depth === null) return false;
  return depth.unreachable_bars - depth.upstream_empty_bars > 0;
}

/** 上游还有更早的（库起点晚于上游起点）：那一段**能**下载回来，是一件可行动的事实。 */
function hasOlderUpstream(entry: MarketDataCoverageEntryResponse): boolean {
  return (
    entry.earliest_known_epoch !== null &&
    entry.covered_from !== null &&
    entry.earliest_known_epoch < entry.covered_from
  );
}

/**
 * 明细行下面那一行小字：**只在真有话说时**才给。
 *
 * 上游起点与库起点是两个问题（见 `market-data-client` 的字段注释），但它不必挤在值字符串里——
 * 挤进去会让每行都长、还把同一个日期抄第二遍。六种情形：
 * - 还没下过 → 不说（这一行连跨度都还没有）；
 * - 没探测过 → 不说；整卡在「重探上游起点」那一行汇总一次，不逐行重复；
 * - 够不上分析窗口、已到上游最早 → 「分析窗口 600 根，实得 370 根（已到上游最早）」；
 * - 够不上分析窗口、上游还有更早的 → 同一句里带上上游起点（那正是还能补回的起点）；
 * - 已探测、上游还有更早的（窗口够得上）→ 不说——它进摘要那一段与聚合行，不在每行重复；
 * - 已探测、库起点正好是上游起点（窗口够得上）→ 「已到上游最早」。
 */
function coverageUpstreamCopy(entry: MarketDataCoverageEntryResponse): string | null {
  if (entry.covered_from === null || entry.earliest_known_epoch === null) return null;
  const depth = entry.window_depth;
  if (depth !== null && depth.unreachable_bars > 0) {
    const windowFact = tWarn("分析窗口 {requested} 根，实得 {available} 根", {
      requested: formatCount(depth.requested_bars),
      available: formatCount(depth.available_bars),
    });
    const reach =
      depth.upstream_empty_bars > 0
        ? tWarn("其中上游确认无数据 {count} 根", {
            count: formatCount(depth.upstream_empty_bars),
          })
        : hasOlderUpstream(entry)
          ? tWarn("上游始于 {date}", { date: formatCoverageDate(entry.earliest_known_epoch, entry.timeframe) })
          : tWarn("已到上游最早");
    return tWarn("{window}（{reach}）", { window: windowFact, reach });
  }
  return entry.earliest_known_epoch === entry.covered_from ? tWarn("已到上游最早") : null;
}

/** 摘要事实：健康周期聚合为「X/X 账上完整」，异常各占一段——
    尚未下载/无法判定是**未知**，只单列计数，绝不并入缺口根数。 */
function coverageFactsCopy(item: MarketDataCoverageResponse): string {
  const notDownloaded = item.timeframes.filter((entry) => entry.covered_from === null);
  const undetermined = item.timeframes.filter((entry) => entry.covered_from !== null && entry.missing_bars === null);
  const holes = item.timeframes.filter((entry) => entry.missing_bars !== null && entry.missing_bars > 0);
  const capped = item.timeframes.filter(isWindowCapped);
  const older = item.timeframes.filter((entry) => hasOlderUpstream(entry) && !isWindowCapped(entry));
  const upstreamEmpty = item.timeframes.filter((entry) => (entry.upstream_empty_bars ?? 0) > 0);
  const parts: string[] = [];
  if (notDownloaded.length > 0) parts.push(tWarn("{count} 个周期尚未下载", { count: notDownloaded.length }));
  if (undetermined.length > 0) parts.push(tWarn("{count} 个周期无法判定", { count: undetermined.length }));
  if (holes.length > 0) {
    const total = holes.reduce((sum, entry) => sum + (entry.missing_bars ?? 0), 0);
    parts.push(
      tWarn("{count}/{total} 有缺口", { count: holes.length, total: item.timeframes.length }),
      tWarn("共 {count} 根", { count: formatCount(total) }),
    );
  }
  if (upstreamEmpty.length > 0) {
    const total = upstreamEmpty.reduce((sum, entry) => sum + (entry.upstream_empty_bars ?? 0), 0);
    parts.push(
      tWarn("{count} 个周期上游确认无数据", { count: upstreamEmpty.length }),
      tWarn("共 {count} 根", { count: formatCount(total) }),
    );
  }
  if (capped.length > 0) parts.push(tWarn("{count} 个周期够不上分析窗口", { count: capped.length }));
  if (older.length > 0) parts.push(tWarn("{count} 个周期上游还有更早的", { count: older.length }));
  if (parts.length === 0)
    parts.push(tWarn("{count}/{total} 账上完整", { count: item.timeframes.length, total: item.timeframes.length }));
  return parts.join(" · ");
}

/**
 * 重探结果那一行：**只在真跑过一次之后**才有话说——没跑过与正在跑都不给结论。
 *
 * 计数是"问到 / 问到几个"，不是"成功几个"：`probed=false` 说的是"这次没问到"（上游报错、
 * 超时、返回空），它与"上游没有更旧的"是两件事——照原样说，不翻译。
 */
function probeResultCopy(batch: EarliestProbeBatch, symbol: string): string | null {
  if (batch.symbol !== symbol || batch.running) return null;
  if (batch.abortedReason) return batch.abortedReason;
  if (batch.missed === 0)
    return tWarn("重探完成：{count}/{total} 个周期都问到了", { count: batch.total, total: batch.total });
  return tWarn("重探完成：问到 {answered}/{total} 个（{missed} 个没问到，可再试一次）", {
    answered: batch.total - batch.missed,
    total: batch.total,
    missed: batch.missed,
  });
}

export function CoverageCard({
  item,
  batch,
  onProbe,
  onCancelProbe,
}: {
  item: MarketDataCoverageResponse;
  batch: EarliestProbeBatch;
  onProbe: (symbol: string, timeframes: string[]) => void;
  onCancelProbe?: () => void;
}) {
  const t = useT();
  if (item.timeframes.length === 0) {
    return (
      <div className="settings-inspector-panel">
        <div className="settings-inspector-row">
          <strong>{item.symbol}</strong>
          <span className="settings-inspector-row__value">
            {t("{facts} · 网关没有给出任何周期。", { facts: fileBytesCopy(item.file_bytes) })}
          </span>
        </div>
      </div>
    );
  }
  // 异常优先：未知最优先（尚未下载 → 无法判定），够不上分析窗口次之
  // （它是"这次分析够不够用"的结论，比"跨度之内缺几根"更靠前），缺口按根数降序；健康聚合成一行。
  const notDownloaded = item.timeframes.filter((entry) => entry.covered_from === null);
  const undetermined = item.timeframes.filter((entry) => entry.covered_from !== null && entry.missing_bars === null);
  const capped = item.timeframes.filter(isWindowCapped);
  const upstreamEmpty = item.timeframes.filter(
    (entry) => (entry.upstream_empty_bars ?? 0) > 0 && !isWindowCapped(entry),
  );
  const holes = item.timeframes
    .filter((entry) => entry.missing_bars !== null && entry.missing_bars > 0 && !isWindowCapped(entry))
    .sort((a, b) => (b.missing_bars ?? 0) - (a.missing_bars ?? 0));
  const older = item.timeframes.filter((entry) => hasOlderUpstream(entry) && !isWindowCapped(entry));
  const healthy = item.timeframes.filter(
    (entry) => entry.missing_bars === 0 && !isWindowCapped(entry) && (entry.upstream_empty_bars ?? 0) === 0,
  );
  const unprobed = item.timeframes.filter(
    (entry) => entry.covered_from !== null && entry.earliest_known_epoch === null,
  );
  const probeCopy = probeResultCopy(batch, item.symbol);
  return (
    <details className="settings-inspector-panel settings-coverage-card settings-collapse">
      {/* 没有 `settings-coverage-card__summary` 这个类名：摘要行的样式只在 `> summary` 上写了一次
。 */}
      <summary>
        <strong>{item.symbol}</strong>
        <span className="settings-coverage-card__facts">
          {fileBytesCopy(item.file_bytes)} · {coverageFactsCopy(item)}
        </span>
        <span className="settings-coverage-card__toggle">
          <ChevronRight size={12} strokeWidth={2} aria-hidden className="settings-collapse__chevron" />
          <span className="settings-collapse__label--closed">{t("展开明细")}</span>
          <span className="settings-collapse__label--open">{t("收起明细")}</span>
        </span>
      </summary>
      <div className="settings-coverage-card__detail">
        {notDownloaded.map((entry) => (
          <CoverageDetailRow entry={entry} key={entry.timeframe} />
        ))}
        {undetermined.map((entry) => (
          <CoverageDetailRow entry={entry} key={entry.timeframe} />
        ))}
        {capped.map((entry) => (
          <CoverageDetailRow entry={entry} key={entry.timeframe} />
        ))}
        {upstreamEmpty.map((entry) => (
          <CoverageDetailRow entry={entry} key={`empty-${entry.timeframe}`} />
        ))}
        {holes.map((entry) => (
          <CoverageDetailRow entry={entry} key={entry.timeframe} />
        ))}
        {older.length > 0 ? (
          <div className="settings-inspector-row">
            <strong>{t("上游还有更早的")}</strong>
            <span className="settings-inspector-row__value">
              {joinList(
                currentUiLanguage(),
                older.map((entry) => formatTimeframeLabel(entry.timeframe, currentUiLanguage())),
              )}
            </span>
          </div>
        ) : null}
        {healthy.length > 0 ? (
          <div className="settings-inspector-row">
            <strong>{t("账上完整")}</strong>
            <span className="settings-inspector-row__value">
              {joinList(
                currentUiLanguage(),
                healthy.map((entry) => formatTimeframeLabel(entry.timeframe, currentUiLanguage())),
              )}
            </span>
          </div>
        ) : null}
        {/* 重探入口：逐周期问一次"上游最早是哪根"。它落在明细里，不在摘要行上——
            摘要行整行是展开/收起的开关，往被操作者里面塞按钮会把"点这一行"的含义搞糊。 */}
        <div className="settings-inspector-row">
          <strong>{t("上游起点")}</strong>
          <span className="settings-inspector-row__value">
            <Button
              disabled={batch.running}
              onClick={() =>
                onProbe(
                  item.symbol,
                  item.timeframes.map((entry) => entry.timeframe),
                )
              }
              size="compact"
              variant="ghost"
            >
              {batch.running && batch.symbol === item.symbol
                ? t("正在问上游 {done}/{total}", { done: batch.done, total: batch.total })
                : t("重探上游起点")}
            </Button>
            {batch.running && batch.symbol === item.symbol && onCancelProbe ? (
              <Button onClick={onCancelProbe} size="compact" variant="quiet">
                {t("取消")}
              </Button>
            ) : null}
            {probeCopy !== null ? (
              <span className="settings-inspector-row__note type-body-xs">{probeCopy}</span>
            ) : unprobed.length > 0 ? (
              <span className="settings-inspector-row__note type-body-xs">
                {t("{count} 个周期尚未确认上游起点", { count: unprobed.length })}
              </span>
            ) : null}
          </span>
        </div>
      </div>
    </details>
  );
}

/** 明细的一行：标签 + 值；值下面可能再跟一行小字（上游起点，见 `coverageUpstreamCopy`）。 */
function CoverageDetailRow({ entry }: { entry: MarketDataCoverageEntryResponse }) {
  const upstream = coverageUpstreamCopy(entry);
  return (
    <div className="settings-inspector-row">
      <strong>{formatTimeframeLabel(entry.timeframe)}</strong>
      <span className="settings-inspector-row__value">
        {coverageSpanCopy(entry)}
        {upstream === null ? null : <span className="settings-inspector-row__note type-body-xs">{upstream}</span>}
      </span>
    </div>
  );
}
