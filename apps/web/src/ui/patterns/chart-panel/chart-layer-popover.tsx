import { ChevronDown, Crosshair, Eye, EyeOff, Layers, Lock, Trash2, Unlock } from "lucide-react";
import { forwardRef, useEffect, useRef, type RefObject } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { chartToolLabel } from "./chart-labels";
import type { ChartPopoverDismissReason } from "./chart-panel-view-types";
import { TOOL_ICONS } from "./chart-tool-rail";
import type { ChartAsset } from "./chart-types";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";

type TriggerProps = {
  count: number;
  open: boolean;
  onToggle: () => void;
};

export const ChartLayerTrigger = forwardRef<HTMLButtonElement, TriggerProps>(function ChartLayerTrigger(
  { count, open, onToggle },
  ref,
) {
  const t = useT();
  return (
    <Button
      aria-expanded={open}
      aria-haspopup="dialog"
      data-testid="layer-menu-trigger"
      leadingIcon={<Layers aria-hidden="true" size={13} />}
      onClick={onToggle}
      ref={ref}
      size="dense"
      trailingIcon={<ChevronDown aria-hidden="true" size={13} />}
      variant={open ? "solid" : "ghost"}
    >
      {t("图层 {count}", { count })}
    </Button>
  );
});

function summarizeAsset(asset: ChartAsset): string {
  if (asset.note && asset.note.trim()) return asset.note.trim();
  const prices = asset.anchors
    .map((anchor) => anchor.price)
    .filter((price): price is string => typeof price === "string" && price.length > 0);
  if (prices.length === 0) return "";
  if (prices.length === 1) return prices[0]!;
  return `${prices[0]} → ${prices[prices.length - 1]}`;
}

export function ChartLayerPopover({
  assets,
  hasAssets = assets.length > 0,
  selectedAssetId,
  timeframe,
  onLocate,
  onRequestClearCanvas,
  onToggleHidden,
  onToggleLock,
  onDelete,
  onDismiss,
  triggerRef,
}: {
  assets: ChartAsset[];
  hasAssets?: boolean;
  selectedAssetId: string | null;
  timeframe: string;
  onLocate: (asset: ChartAsset) => void;
  onRequestClearCanvas?: () => void;
  onToggleHidden: (asset: ChartAsset) => void;
  onToggleLock: (asset: ChartAsset) => void;
  onDelete: (asset: ChartAsset) => void;
  onDismiss: (reason: ChartPopoverDismissReason) => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
}) {
  const t = useT();
  const rootRef = useRef<HTMLDivElement>(null);

  useChartPopoverDismiss({ onDismiss, panelRef: rootRef, triggerRef });
  useEffect(() => rootRef.current?.focus(), []);

  return (
    <div
      aria-label={t("图层列表")}
      className="chart-panel__layer-popover"
      data-chart-popover=""
      data-overlay-surface=""
      data-testid="layer-popover"
      ref={rootRef}
      role="group"
      tabIndex={-1}
    >
      <div className="chart-panel__layer-popover-head">
        <span className="chart-panel__indicator-group-title">
          {t("当前交易对图层（{count}）", { count: assets.length })}
        </span>
        {onRequestClearCanvas ? (
          <Button disabled={!hasAssets} onClick={onRequestClearCanvas} size="dense" variant="ghost">
            {t("清空画布")}
          </Button>
        ) : null}
      </div>
      {assets.length === 0 ? (
        <p className="chart-panel__indicator-empty">{t("当前交易对还没有手绘或保留的图层。")}</p>
      ) : (
        <ul className="chart-panel__layer-list">
          {assets.map((asset) => {
            const Icon = TOOL_ICONS[asset.kind];
            const kindLabel = chartToolLabel(asset.kind);
            const summary = summarizeAsset(asset);
            const isHidden = asset.style.hidden === true;
            const isLocked = asset.style.locked === true;
            const isRestrictedOut = asset.visibility_mode !== "all" && !asset.visibility_timeframes.includes(timeframe);
            const isSelected = selectedAssetId === asset.asset_id;
            return (
              <li key={asset.asset_id} className={`chart-panel__layer-row${isSelected ? " is-selected" : ""}`}>
                <button
                  type="button"
                  className="chart-panel__layer-locate"
                  onClick={() => onLocate(asset)}
                  title={t("定位并选中：{label}", { label: summary ? `${kindLabel} · ${summary}` : kindLabel })}
                >
                  <Icon size={15} strokeWidth={1.7} />
                  <span className="chart-panel__layer-meta">
                    <span className="chart-panel__layer-title">{kindLabel}</span>
                    {summary ? <span className="chart-panel__layer-sub">{summary}</span> : null}
                  </span>
                  {isHidden ? (
                    <span className="chart-panel__layer-badge">{t("已隐")}</span>
                  ) : isRestrictedOut ? (
                    <span className="chart-panel__layer-badge">{t("非本周期")}</span>
                  ) : (
                    <Crosshair aria-hidden="true" className="chart-panel__layer-locate-icon" size={12} />
                  )}
                </button>
                <div className="chart-panel__layer-actions">
                  <button
                    type="button"
                    className="chart-panel__layer-icon-btn"
                    aria-label={
                      isHidden
                        ? t("显示图层 {label}", { label: kindLabel })
                        : t("隐藏图层 {label}", { label: kindLabel })
                    }
                    aria-pressed={isHidden}
                    title={isHidden ? t("显示该图层") : t("隐藏该图层")}
                    onClick={() => onToggleHidden(asset)}
                  >
                    {isHidden ? <EyeOff aria-hidden="true" size={13} /> : <Eye aria-hidden="true" size={13} />}
                  </button>
                  <button
                    type="button"
                    className="chart-panel__layer-icon-btn"
                    aria-label={
                      isLocked
                        ? t("解锁图层 {label}", { label: kindLabel })
                        : t("锁定图层 {label}", { label: kindLabel })
                    }
                    aria-pressed={isLocked}
                    title={isLocked ? t("解锁") : t("锁定")}
                    onClick={() => onToggleLock(asset)}
                  >
                    {isLocked ? <Lock aria-hidden="true" size={13} /> : <Unlock aria-hidden="true" size={13} />}
                  </button>
                  <button
                    type="button"
                    className="chart-panel__layer-icon-btn chart-panel__layer-delete"
                    aria-label={t("删除图层 {label}", { label: kindLabel })}
                    title={t("删除")}
                    onClick={() => onDelete(asset)}
                  >
                    <Trash2 aria-hidden="true" size={13} />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
