import { Eye, ScanSearch } from "lucide-react";
import { memo, useCallback } from "react";

import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { RecognitionScale } from "@/generated/gateway-contracts";
import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatShortTimestampOrDash, formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { SegmentedControl } from "@/ui/primitives/segmented-control/SegmentedControl";

import { timeframeMs } from "../constants";
import { ResearchEmptyState } from "../research-empty-state";
import { RecognitionCard } from "./RecognitionCard";
import type { RecognitionItemResponse } from "@/ui/domains/workspace/recognition-client";
import type { RecognitionFilter, WorkspaceRecognitionGroup } from "./use-workspace-recognition";

const CATEGORY_TABS: ReadonlyArray<{ id: RecognitionFilter; label: string }> = [
  { id: "all", label: "全部" },
  { id: "trend_channel", label: "趋势" },
  { id: "sr_fib", label: "支阻" },
  { id: "classic_pattern", label: "形态" },
  { id: "signal_divergence", label: "背离" },
];

const SCALE_OPTIONS: ReadonlyArray<{ id: RecognitionScale; label: string }> = [
  { id: "standard", label: "标准" },
  { id: "macro", label: "大结构" },
];

interface WorkspaceRecognitionPanelProps {
  symbol: string;
  timeframe: string;
  recognition: WorkspaceRecognitionGroup;
  onAskInChat?: (prompt: string) => void;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}

export const WorkspaceRecognitionPanel = memo(function WorkspaceRecognitionPanel({
  symbol,
  timeframe,
  recognition,
  onAskInChat,
  onOpenMarketData,
}: WorkspaceRecognitionPanelProps) {
  const t = useT();
  const language = useUiLanguage();
  const timeframeLabel = formatTimeframeLabel(timeframe, language);
  const {
    scale,
    setScale,
    categoryFilter,
    setCategoryFilter,
    previewGroup,
    togglePreviewGroup,
    loadState,
    loadError,
    retryScan,
    scan,
    filteredItems,
    countsByCategory,
    selectedItemId,
    setHoveredItemId,
    selectItem,
    adoptItem,
    matchedAssetIds,
  } = recognition;

  const handleAskAssistant = useCallback(
    (item: RecognitionItemResponse) => {
      if (!onAskInChat) return;
      const confluencePart = item.confluence_note ? t("（{note}）", { note: item.confluence_note }) : "";
      const prompt = t(
        "请结合当前 {symbol} {timeframe} 已收盘盘面，评估这条识别结构：【{title}】（{evidence}）{confluence}。它的几何有效性、关键防守位与后续推演是什么？",
        {
          symbol,
          timeframe: timeframeLabel,
          title: item.title,
          evidence: item.evidence,
          confluence: confluencePart,
        },
      );
      onAskInChat(prompt);
    },
    [onAskInChat, symbol, t, timeframeLabel],
  );

  const asOfCloseMs = scan?.as_of ? Date.parse(scan.as_of) + timeframeMs(timeframe) : Number.NaN;
  const asOfIso = Number.isFinite(asOfCloseMs) ? new Date(asOfCloseMs).toISOString() : null;
  const asOfShortLabel = asOfIso ? formatShortTimestampOrDash(asOfIso) : null;
  const asOfFullLabel = asOfIso ? formatTimestampOrDash(asOfIso) : null;
  // 切换品种/周期/尺度后，当前维度结果未返回前保持扫描态，绝不闪烁一帧“未测到结构”。
  const isScanning =
    !scan && !loadError && (loadState === "loading" || loadState === "idle" || loadState === "success");
  const isFilteredEmpty = filteredItems.length === 0 && categoryFilter !== "all" && countsByCategory.all > 0;

  return (
    <section className="recognition-panel" aria-label={t("图表结构识别")}>
      <header className="recognition-panel__header">
        <div className="recognition-panel__meta-row">
          <span
            className="recognition-panel__basis"
            title={
              asOfFullLabel
                ? t("{timeframe} · 截至 {time} 收盘", {
                    timeframe: timeframeLabel,
                    time: asOfFullLabel,
                  })
                : undefined
            }
          >
            {asOfShortLabel
              ? t("{timeframe} · 截至 {time} 收盘", {
                  timeframe: timeframeLabel,
                  time: asOfShortLabel,
                })
              : timeframeLabel}
          </span>
          <SegmentedControl
            ariaLabel={t("识别尺度")}
            onValueChange={(next) => setScale(next === "macro" ? "macro" : "standard")}
            options={SCALE_OPTIONS.map((opt) => ({ value: opt.id, label: t(opt.label) }))}
            size="compact"
            value={scale}
          />
        </div>

        <div className="recognition-panel__categories" role="group" aria-label={t("识别类别筛选")}>
          {CATEGORY_TABS.map((cat) => {
            const count = countsByCategory[cat.id];
            const active = categoryFilter === cat.id;
            return (
              <button
                key={cat.id}
                type="button"
                className={`recognition-panel__cat-tab${active ? " is-active" : ""}`}
                aria-pressed={active}
                onClick={() => setCategoryFilter(cat.id)}
              >
                <span>{t(cat.label)}</span>
                {count > 0 ? <span className="recognition-panel__cat-count">{count}</span> : null}
              </button>
            );
          })}
        </div>
      </header>

      <div className="recognition-panel__body">
        {loadError ? (
          <div className="recognition-panel__error" role="alert">
            <span>{formatErrorFact(loadError)}</span>
            <Button size="dense" variant="quiet" onClick={retryScan}>
              {t("重试")}
            </Button>
          </div>
        ) : isScanning ? (
          <div className="recognition-panel__empty">
            <ResearchEmptyState
              icon={<ScanSearch size={20} strokeWidth={1.8} />}
              title={t("正在扫描已收盘 K 线")}
              detail={t("正在本地核对趋势线、关键支阻、经典形态与背离结构…")}
            />
          </div>
        ) : scan?.status === "no_data" ? (
          <div className="recognition-panel__empty">
            <ResearchEmptyState
              icon={<ScanSearch size={20} strokeWidth={1.8} />}
              title={t("暂无本地 K 线样本")}
              detail={t("待当前交易对的已收盘 K 线载入本地后，自动执行结构扫描。")}
              action={
                onOpenMarketData ? (
                  <Button
                    size="dense"
                    variant="quiet"
                    onClick={() => onOpenMarketData({ focusSymbol: symbol, scope: "focus" })}
                  >
                    {t("下载 {symbol} 历史", { symbol })}
                  </Button>
                ) : null
              }
            />
          </div>
        ) : scan?.status === "insufficient_bars" ? (
          <div className="recognition-panel__empty">
            <ResearchEmptyState
              icon={<ScanSearch size={20} strokeWidth={1.8} />}
              title={t("已收盘 K 线样本不足")}
              detail={t("当前周期仅有 {scanned} 根已收盘 K 线，至少需要 {required} 根才可可靠判定结构与形态。", {
                scanned: scan.bars_scanned,
                required: scan.min_bars_required,
              })}
              action={
                onOpenMarketData ? (
                  <Button
                    size="dense"
                    variant="quiet"
                    onClick={() => onOpenMarketData({ focusSymbol: symbol, scope: "focus" })}
                  >
                    {t("下载 {symbol} 历史", { symbol })}
                  </Button>
                ) : null
              }
            />
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="recognition-panel__empty">
            <ResearchEmptyState
              icon={<ScanSearch size={20} strokeWidth={1.8} />}
              title={isFilteredEmpty ? t("该类别下暂无达标项") : t("当前窗口未测到严格达标结构")}
              detail={
                isFilteredEmpty
                  ? t("当前窗口共识别到 {total} 项其他类别结构，可切回「全部」查看。", {
                      total: countsByCategory.all,
                    })
                  : t("当前已收盘窗口内暂无满足无贯穿与对称度门槛的结构，可切换「大结构」尺度或其他周期查看。")
              }
            />
          </div>
        ) : (
          <>
            <div className="recognition-panel__toolbar" data-testid="recognition-toolbar">
              <span className="recognition-panel__count">
                {filteredItems.length === 1
                  ? t("共 1 项结构")
                  : t("共 {count} 项结构", { count: filteredItems.length })}
              </span>
              <Button
                size="dense"
                variant={previewGroup ? "solid" : "quiet"}
                aria-pressed={previewGroup}
                leadingIcon={<Eye size={12} />}
                onClick={togglePreviewGroup}
              >
                {t("预览本组")}
              </Button>
            </div>
            <ul className="recognition-panel__list" data-testid="recognition-list">
              {filteredItems.map((item) => (
                <RecognitionCard
                  key={item.item_id}
                  item={item}
                  isSelected={selectedItemId === item.item_id}
                  isOnCanvas={matchedAssetIds.has(item.item_id)}
                  onSelect={selectItem}
                  onHoverChange={setHoveredItemId}
                  onAdopt={adoptItem}
                  onAskAssistant={onAskInChat ? handleAskAssistant : undefined}
                />
              ))}
            </ul>
          </>
        )}
      </div>
    </section>
  );
});
