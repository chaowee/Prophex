import { useEffect, useRef, useState } from "react";
import { Eye, EyeOff } from "lucide-react";

import { subscribeOpenChartAlertsPopover } from "@/ui/lib/alerts-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { ConfirmDialog } from "@/ui/primitives/confirm";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

import { ChartFeedbackLayer } from "./ChartFeedbackLayer";
import { ChartAlertPopover, ChartAlertTrigger } from "./chart-alert-popover";
import { ChartGapPopover, ChartGapTrigger } from "./chart-gap-popover";
import { ChartIndicatorMenu, ChartIndicatorTrigger } from "./chart-indicator-menu";
import { ChartLayerPopover, ChartLayerTrigger } from "./chart-layer-popover";
import { ChartAssetContextMenu } from "./chart-object-context-menu";
import { isOverlaySurfaceTarget } from "./chart-overlay-surface";
import { ChartAssetToolbar, ChartStage } from "./chart-panel-overlays";
import { dedupeIndicatorInstances } from "./chart-panel-runtime";
import type { ChartPanelViewProps, ChartPopoverDismissReason } from "./chart-panel-view-types";
import { ToolRail } from "./chart-tool-rail-view";
import type { ChartIndicatorInstance } from "./chart-types";

export function ChartPanelView(props: ChartPanelViewProps) {
  const t = useT();
  const { assetMenuAnchor, onClearAssetContext } = props;
  const anyInChartMenuOpen = Boolean(assetMenuAnchor);
  useEffect(() => {
    if (!anyInChartMenuOpen) return;
    const onPointerDown = (event: globalThis.PointerEvent) => {
      if (isOverlaySurfaceTarget(event.target)) return;
      onClearAssetContext();
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [anyInChartMenuOpen, onClearAssetContext]);

  const [indicatorsOpen, setIndicatorsOpen] = useState(false);
  const [gapsOpen, setGapsOpen] = useState(false);
  const [layersOpen, setLayersOpen] = useState(false);
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [clearCanvasOpen, setClearCanvasOpen] = useState(false);

  useEffect(() => {
    return subscribeOpenChartAlertsPopover(() => {
      setIndicatorsOpen(false);
      setGapsOpen(false);
      setLayersOpen(false);
      setAlertsOpen(true);
    });
  }, []);
  const indicatorTriggerRef = useRef<HTMLButtonElement>(null);
  const gapTriggerRef = useRef<HTMLButtonElement>(null);
  const layerTriggerRef = useRef<HTMLButtonElement>(null);
  const alertTriggerRef = useRef<HTMLButtonElement>(null);
  const instances = props.indicatorInstances;
  const isGapsOpen = gapsOpen && props.windowGaps.length > 0;

  const commitInstances = (next: ChartIndicatorInstance[]) =>
    props.onIndicatorsChange?.(dedupeIndicatorInstances(next));

  const closePopover = (reason: ChartPopoverDismissReason) => {
    setIndicatorsOpen(false);
    if (reason === "escape") indicatorTriggerRef.current?.focus();
  };

  const closeGapPopover = (reason: ChartPopoverDismissReason) => {
    setGapsOpen(false);
    if (reason === "escape") gapTriggerRef.current?.focus();
  };

  const closeLayerPopover = (reason: ChartPopoverDismissReason) => {
    setLayersOpen(false);
    if (reason === "escape") layerTriggerRef.current?.focus();
  };

  const closeAlertPopover = (reason: ChartPopoverDismissReason) => {
    setAlertsOpen(false);
    if (reason === "escape") alertTriggerRef.current?.focus();
  };

  return (
    <section className="chart-panel" aria-label={t("{symbol} 主观交易画布", { symbol: props.symbol })}>
      <div className="chart-panel__control-bar">
        <div aria-label={t("指标")} className="chart-panel__command-group" role="group">
          <ChartIndicatorTrigger
            count={instances.length}
            onToggle={() => {
              setGapsOpen(false);
              setLayersOpen(false);
              setAlertsOpen(false);
              setIndicatorsOpen((open) => !open);
            }}
            open={indicatorsOpen}
            ref={indicatorTriggerRef}
          />
        </div>
        {props.windowGaps.length > 0 ? (
          <div aria-label={t("数据完整性")} className="chart-panel__command-group" role="group">
            <ChartGapTrigger
              gaps={props.windowGaps}
              onToggle={() => {
                setIndicatorsOpen(false);
                setLayersOpen(false);
                setAlertsOpen(false);
                setGapsOpen((open) => !open);
              }}
              open={isGapsOpen}
              ref={gapTriggerRef}
            />
          </div>
        ) : null}
        <div
          aria-label={t("对象操作")}
          className="chart-panel__command-group chart-panel__command-group--end"
          role="group"
        >
          <ChartAlertTrigger
            onToggle={() => {
              setIndicatorsOpen(false);
              setGapsOpen(false);
              setLayersOpen(false);
              setAlertsOpen((open) => !open);
            }}
            open={alertsOpen}
            ref={alertTriggerRef}
          />
          <ChartLayerTrigger
            count={props.layerCount}
            onToggle={() => {
              setIndicatorsOpen(false);
              setGapsOpen(false);
              setAlertsOpen(false);
              setLayersOpen((open) => !open);
            }}
            open={layersOpen}
            ref={layerTriggerRef}
          />
          <Button
            aria-pressed={props.layersHidden}
            onClick={props.onToggleLayersHidden}
            size="dense"
            title={t("共 {count} 个图层", { count: props.layerCount })}
            trailingIcon={
              props.layersHidden ? <EyeOff aria-hidden="true" size={13} /> : <Eye aria-hidden="true" size={13} />
            }
            variant={props.layersHidden ? "solid" : "ghost"}
          >
            {props.layersHidden ? t("显示图层") : t("隐藏图层")}
          </Button>
          <Button
            aria-pressed={props.selectionMode}
            disabled={props.layersHidden}
            onClick={props.onToggleSelection}
            size="dense"
            title={
              props.layersHidden
                ? t("已开启隐藏图层，显示图层后可批量选择")
                : t("拖拽选择与选择框相交的图层；按 Shift 可追加选择")
            }
            variant={props.selectionMode ? "solid" : "ghost"}
          >
            {t("批量选择")}
          </Button>
          <Button disabled={!props.hasSelection} onClick={props.onDeleteSelected} size="dense" variant="ghost">
            {t("删除所选")}
          </Button>
          <Button disabled={!props.hasAssets} onClick={() => setClearCanvasOpen(true)} size="dense" variant="ghost">
            {t("清空画布")}
          </Button>
          <Button disabled={!props.canUndo} onClick={props.onUndo} size="dense" variant="ghost">
            {t("撤销")}
          </Button>
          <Button disabled={!props.canRedo} onClick={props.onRedo} size="dense" variant="ghost">
            {t("重做")}
          </Button>
        </div>
      </div>
      <OverlayPresence open={indicatorsOpen}>
        {indicatorsOpen ? (
          <ChartIndicatorMenu
            instances={instances}
            onCommit={commitInstances}
            onDismiss={closePopover}
            triggerRef={indicatorTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={isGapsOpen}>
        {isGapsOpen ? (
          <ChartGapPopover
            gaps={props.windowGaps}
            onDismiss={closeGapPopover}
            sourceUnavailable={props.gapSourceUnavailable}
            timezone={props.timezone}
            triggerRef={gapTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={alertsOpen}>
        {alertsOpen ? (
          <ChartAlertPopover
            assets={props.assets}
            monitoringDegraded={props.gapSourceUnavailable || props.streamConnected === false}
            onDismiss={closeAlertPopover}
            onLocateAsset={props.onLocateAsset}
            symbol={props.symbol}
            timeframe={props.timeframe}
            triggerRef={alertTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={layersOpen}>
        {layersOpen ? (
          <ChartLayerPopover
            assets={props.assets}
            selectedAssetId={props.selectedAsset?.asset_id ?? null}
            timeframe={props.timeframe}
            onLocate={(asset) => {
              props.onLocateAsset(asset);
              setLayersOpen(false);
            }}
            onToggleHidden={props.onToggleAssetHidden}
            onToggleLock={props.onToggleAssetLock}
            onDelete={props.onDeleteAssetItem}
            onDismiss={closeLayerPopover}
            triggerRef={layerTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <div className="chart-panel__workarea" data-testid="chart-panel__workarea">
        <ToolRail
          activeTool={props.activeTool}
          magnetMode={props.magnetMode}
          onToggleMagnet={props.onToggleMagnetMode}
          lockDrawing={props.lockDrawing}
          onToggleLockDrawing={props.onToggleLockDrawing}
          rememberedDrawerTools={props.rememberedDrawerTools}
          onCreate={props.onCreateAsset}
        />
        <ChartStage {...props} />
      </div>
      <ChartFeedbackLayer feedback={props.feedback} onDismiss={props.onFeedbackDismiss} />
      {props.selectedAsset ? (
        <ChartAssetToolbar
          asset={props.selectedAsset}
          saveState={props.selectedAssetSaveState}
          alertArmed={props.selectedAssetAlertArmed}
          onToggleAlert={props.onToggleSelectedAssetAlert}
          onDuplicate={props.onDuplicateSelectedAsset}
          onToggleLock={props.onToggleSelectedAssetLock}
          onToggleTimeframeScope={props.onToggleSelectedAssetTimeframeScope}
          onDelete={props.onDeleteSelectedAsset}
          onOpenEditor={props.onOpenAssetEditor}
          anchor={props.assetToolbarAnchor}
        />
      ) : null}
      <OverlayPresence open={Boolean(props.assetMenuAnchor && props.selectedAsset)}>
        {props.assetMenuAnchor && props.selectedAsset ? (
          <ChartAssetContextMenu
            anchor={props.assetMenuAnchor}
            object={props.selectedAsset}
            alertArmed={props.selectedAssetAlertArmed}
            onToggleAlert={
              props.onToggleSelectedAssetAlert
                ? () => {
                    props.onToggleSelectedAssetAlert?.();
                    props.onCloseAssetMenu();
                  }
                : undefined
            }
            onClose={props.onCloseAssetMenu}
            onDelete={() => {
              props.onDeleteSelectedAsset();
              props.onCloseAssetMenu();
            }}
            onDuplicate={() => {
              props.onDuplicateSelectedAsset();
              props.onCloseAssetMenu();
            }}
            onOpenEditor={() => {
              props.onOpenAssetEditor();
              props.onCloseAssetMenu();
            }}
            onToggleLock={() => {
              props.onToggleSelectedAssetLock();
              props.onCloseAssetMenu();
            }}
          />
        ) : null}
      </OverlayPresence>
      <ConfirmDialog
        cancelLabel={t("取消")}
        confirmLabel={t("清空")}
        description={t("将移除当前交易对的全部未锁定图层，清空后可通过「撤销」恢复。")}
        onClose={() => setClearCanvasOpen(false)}
        onConfirm={() => {
          setClearCanvasOpen(false);
          props.onClearCanvas();
        }}
        open={clearCanvasOpen}
        title={t("清空画布")}
      />
    </section>
  );
}
