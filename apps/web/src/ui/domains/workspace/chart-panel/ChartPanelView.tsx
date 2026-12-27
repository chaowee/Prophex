import { useEffect, useRef, useState } from "react";
import { Eye, EyeOff, Redo2, Undo2 } from "lucide-react";

import { subscribeOpenChartAlertsPopover } from "@/ui/lib/alerts-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { ConfirmDialog } from "@/ui/primitives/confirm";
import { IconButton } from "@/ui/primitives/icon-button";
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
  const { market, canvas, layers, selection, selectedAsset, feedback } = props;
  const { menuAnchor, onClearContext } = selectedAsset;
  const anyInChartMenuOpen = Boolean(menuAnchor);
  useEffect(() => {
    if (!anyInChartMenuOpen) return;
    const onPointerDown = (event: globalThis.PointerEvent) => {
      if (isOverlaySurfaceTarget(event.target)) return;
      onClearContext();
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [anyInChartMenuOpen, onClearContext]);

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
      onClearContext();
      setAlertsOpen(true);
    });
  }, [onClearContext]);
  const indicatorTriggerRef = useRef<HTMLButtonElement>(null);
  const gapTriggerRef = useRef<HTMLButtonElement>(null);
  const layerTriggerRef = useRef<HTMLButtonElement>(null);
  const alertTriggerRef = useRef<HTMLButtonElement>(null);
  const instances = market.indicatorInstances;
  const isGapsOpen = gapsOpen && market.windowGaps.length > 0;

  const commitInstances = (next: ChartIndicatorInstance[]) =>
    market.onIndicatorsChange?.(dedupeIndicatorInstances(next));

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
    <section className="chart-panel" aria-label={t("{symbol} 主观交易画布", { symbol: market.symbol })}>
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
        {market.windowGaps.length > 0 ? (
          <div aria-label={t("数据完整性")} className="chart-panel__command-group" role="group">
            <ChartGapTrigger
              gaps={market.windowGaps}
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
            count={layers.layerCount}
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
            aria-pressed={layers.layersHidden}
            onClick={layers.onToggleLayersHidden}
            size="dense"
            title={t("共 {count} 个图层", { count: layers.layerCount })}
            trailingIcon={
              layers.layersHidden ? <EyeOff aria-hidden="true" size={13} /> : <Eye aria-hidden="true" size={13} />
            }
            variant={layers.layersHidden ? "solid" : "ghost"}
          >
            {layers.layersHidden ? t("显示图层") : t("隐藏图层")}
          </Button>
          <Button
            aria-pressed={selection.selectionMode}
            disabled={layers.layersHidden}
            onClick={selection.onToggleSelection}
            size="dense"
            title={
              layers.layersHidden
                ? t("已开启隐藏图层，显示图层后可批量选择")
                : t("拖拽选择与选择框相交的图层；按 Shift 可追加选择")
            }
            variant={selection.selectionMode ? "solid" : "ghost"}
          >
            {t("批量选择")}
          </Button>
          {selection.selectionMode || selection.hasSelection ? (
            <Button
              disabled={!selection.hasSelection}
              onClick={selection.onDeleteSelected}
              size="dense"
              variant="ghost"
            >
              {t("删除所选")}
            </Button>
          ) : null}
          <IconButton
            disabled={!canvas.canUndo}
            icon={<Undo2 aria-hidden="true" />}
            label={t("撤销")}
            onClick={canvas.onUndo}
            size="dense"
            variant="subtle"
          />
          <IconButton
            disabled={!canvas.canRedo}
            icon={<Redo2 aria-hidden="true" />}
            label={t("重做")}
            onClick={canvas.onRedo}
            size="dense"
            variant="subtle"
          />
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
            gaps={market.windowGaps}
            onDismiss={closeGapPopover}
            onOpenMarketData={market.onOpenMarketData}
            sourceUnavailable={market.gapSourceUnavailable}
            timezone={market.timezone}
            triggerRef={gapTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={alertsOpen}>
        {alertsOpen ? (
          <ChartAlertPopover
            assets={layers.assets}
            monitoringDegraded={market.gapSourceUnavailable || market.streamConnected === false}
            onDismiss={closeAlertPopover}
            onLocateAsset={layers.onLocateAsset}
            symbol={market.symbol}
            timeframe={market.timeframe}
            triggerRef={alertTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={layersOpen}>
        {layersOpen ? (
          <ChartLayerPopover
            assets={layers.assets}
            hasAssets={layers.hasAssets}
            selectedAssetId={selectedAsset.asset?.asset_id ?? null}
            timeframe={market.timeframe}
            onLocate={(asset) => {
              layers.onLocateAsset(asset);
              setLayersOpen(false);
            }}
            onRequestClearCanvas={() => {
              setLayersOpen(false);
              setClearCanvasOpen(true);
            }}
            onToggleHidden={layers.onToggleAssetHidden}
            onToggleLock={layers.onToggleAssetLock}
            onDelete={layers.onDeleteAssetItem}
            onDismiss={closeLayerPopover}
            triggerRef={layerTriggerRef}
          />
        ) : null}
      </OverlayPresence>
      <div className="chart-panel__workarea" data-testid="chart-panel__workarea">
        <ToolRail
          activeTool={canvas.activeTool}
          magnetMode={canvas.magnetMode}
          onToggleMagnet={canvas.onToggleMagnetMode}
          lockDrawing={canvas.lockDrawing}
          onToggleLockDrawing={canvas.onToggleLockDrawing}
          rememberedDrawerTools={canvas.rememberedDrawerTools}
          onCreate={canvas.onCreateAsset}
        />
        <ChartStage {...props} />
      </div>
      <ChartFeedbackLayer feedback={feedback.model} onDismiss={feedback.onDismiss} />
      <OverlayPresence open={Boolean(selectedAsset.asset)}>
        {selectedAsset.asset ? (
          <ChartAssetToolbar
            asset={selectedAsset.asset}
            saveState={selectedAsset.saveState}
            alertArmed={selectedAsset.alertArmed}
            onToggleAlert={selectedAsset.onToggleAlert}
            onDuplicate={selectedAsset.onDuplicate}
            onToggleLock={selectedAsset.onToggleLock}
            onToggleTimeframeScope={selectedAsset.onToggleTimeframeScope}
            onDelete={selectedAsset.onDelete}
            onOpenEditor={selectedAsset.onOpenEditor}
            anchor={selectedAsset.toolbarAnchor}
          />
        ) : null}
      </OverlayPresence>
      <OverlayPresence open={Boolean(selectedAsset.menuAnchor && selectedAsset.asset)}>
        {selectedAsset.menuAnchor && selectedAsset.asset ? (
          <ChartAssetContextMenu
            anchor={selectedAsset.menuAnchor}
            object={selectedAsset.asset}
            alertArmed={selectedAsset.alertArmed}
            onToggleAlert={
              selectedAsset.onToggleAlert
                ? () => {
                    selectedAsset.onToggleAlert?.();
                    selectedAsset.onCloseMenu();
                  }
                : undefined
            }
            onClose={selectedAsset.onCloseMenu}
            onDelete={() => {
              selectedAsset.onDelete();
              selectedAsset.onCloseMenu();
            }}
            onDuplicate={() => {
              selectedAsset.onDuplicate();
              selectedAsset.onCloseMenu();
            }}
            onOpenEditor={() => {
              selectedAsset.onOpenEditor();
              selectedAsset.onCloseMenu();
            }}
            onToggleLock={() => {
              selectedAsset.onToggleLock();
              selectedAsset.onCloseMenu();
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
          canvas.onClearCanvas();
        }}
        open={clearCanvasOpen}
        title={t("清空画布")}
      />
    </section>
  );
}
