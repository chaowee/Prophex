import { Bell, Clock, Copy, Lock, PenLine, Trash2, Unlock } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import { resolveAnnotationPosition } from "./annotation-position";
import { ChartAxisControls } from "./chart-axis-controls";
import { chartToolLabel } from "./chart-labels";
import type { ChartPanelViewProps } from "./chart-panel-view-types";
import type { ChartAsset, ChartAssetSaveState } from "./chart-types";
import { useAnchoredOverlayPosition } from "./use-anchored-overlay-position";
import { isAlertableAsset } from "./use-selected-asset-alert";

const TOOLBAR_SURFACE_SELECTOR =
  ".chart-panel__feedback, .chart-panel__annotation-input, .chart-panel__discard-confirm, .chart-panel__indicator-menu, .chart-panel__layer-popover, .chart-panel__alert-popover, .chart-panel__gap-popover, .chart-panel__tool-flyout";
export const MENU_SURFACE_SELECTOR =
  ".chart-panel__feedback, .chart-panel__object-toolbar, .chart-panel__annotation-input, .chart-panel__discard-confirm, .chart-panel__indicator-menu, .chart-panel__layer-popover, .chart-panel__alert-popover, .chart-panel__gap-popover, .chart-panel__tool-flyout";

export function ChartAssetToolbar({
  asset,
  saveState,
  alertArmed = false,
  onToggleAlert,
  onDuplicate,
  onToggleLock,
  onToggleTimeframeScope,
  onDelete,
  onOpenEditor,
  anchor,
}: {
  asset: ChartAsset;
  saveState: ChartAssetSaveState | null;
  alertArmed?: boolean;
  onToggleAlert?: () => void;
  onDuplicate: () => void;
  onToggleLock: () => void;
  onToggleTimeframeScope: () => void;
  onDelete: () => void;
  onOpenEditor: () => void;
  anchor: { x: number; y: number } | null;
}) {
  const t = useT();
  const locked = asset.style.locked === true;
  const restricted = asset.visibility_mode === "timeframe_restricted";
  const { position, ref: toolbarRef } = useAnchoredOverlayPosition({
    anchor,
    surfaceSelector: TOOLBAR_SURFACE_SELECTOR,
  });
  const stateLabel = saveState === "error" ? t("保存失败") : saveState === "conflict" ? t("已按服务器版本刷新") : null;
  return (
    <div
      ref={toolbarRef}
      className="chart-panel__object-toolbar"
      data-overlay-surface=""
      role="toolbar"
      aria-label={t("已选图层操作")}
      style={{ left: position.left, top: position.top, right: "auto" }}
    >
      <span className="chart-panel__object-toolbar-title" title={chartToolLabel(asset.kind)}>
        {chartToolLabel(asset.kind)}
      </span>
      {asset.note ? (
        <span className="chart-panel__object-note type-label-md" data-testid="object-note" title={asset.note}>
          {asset.note}
        </span>
      ) : null}
      {stateLabel ? (
        <span className={`chart-panel__object-state type-label-md chart-panel__object-state--${saveState}`}>
          {stateLabel}
        </span>
      ) : null}
      <button type="button" aria-label={t("编辑图层")} title={t("编辑备注、颜色与线型")} onClick={onOpenEditor}>
        <PenLine aria-hidden="true" size={14} />
      </button>
      {isAlertableAsset(asset) && onToggleAlert ? (
        <button
          type="button"
          aria-label={alertArmed ? t("取消图层触价提醒") : t("设防图层触价提醒")}
          aria-pressed={alertArmed}
          data-testid="object-toolbar-alert"
          title={alertArmed ? t("已设防触价提醒，点击取消") : t("在此图层设防触价提醒")}
          onClick={onToggleAlert}
        >
          <Bell aria-hidden="true" size={14} />
        </button>
      ) : null}
      <button
        type="button"
        aria-label={restricted ? t("切回全周期可见") : t("限制为当前及更小周期可见")}
        aria-pressed={restricted}
        title={restricted ? t("已限制可见周期，点击恢复全周期可见") : t("仅在当前及更小周期显示该图层")}
        onClick={onToggleTimeframeScope}
      >
        <Clock aria-hidden="true" size={14} />
      </button>
      <button type="button" aria-label={t("复制图层")} title={t("复制")} onClick={onDuplicate}>
        <Copy size={14} />
      </button>
      <button
        type="button"
        aria-label={locked ? t("解锁图层") : t("锁定图层")}
        aria-pressed={locked}
        title={locked ? t("已锁定，点击解锁") : t("未锁定，点击锁定")}
        onClick={onToggleLock}
      >
        {locked ? <Lock size={14} /> : <Unlock size={14} />}
      </button>
      <button
        type="button"
        className="chart-panel__object-toolbar-delete"
        aria-label={t("删除图层")}
        title={t("删除")}
        onClick={onDelete}
      >
        <Trash2 size={14} />
      </button>
    </div>
  );
}

function AnnotationInput({
  annotation,
  onSubmit,
  onCancel,
  onDiscard,
}: {
  annotation: NonNullable<ChartPanelViewProps["annotation"]["pending"]>;
  onSubmit: (note: string) => void;
  onCancel: () => void;
  onDiscard: () => void;
}) {
  const t = useT();
  const fallback = annotation.tool === "text" ? t("文本") : t("标记");
  const [value, setValue] = useState(annotation.draft.note ?? "");
  const [position, setPosition] = useState({ left: annotation.position.x, top: annotation.position.y });
  const formRef = useRef<HTMLFormElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => inputRef.current?.focus(), []);
  useLayoutEffect(() => {
    const form = formRef.current;
    const stage = form?.closest<HTMLElement>(".chart-panel__stage");
    if (!form || !stage) return;
    const updatePosition = () => {
      const editor = form.getBoundingClientRect();
      const bounds = stage.getBoundingClientRect();
      const bottomFeedback = stage
        .closest(".chart-panel")
        ?.querySelector<HTMLElement>(".chart-panel__feedback--bottom");
      const reserved = bottomFeedback ? bottomFeedback.getBoundingClientRect().height + 16 : 16;
      setPosition(
        resolveAnnotationPosition({
          anchor: annotation.position,
          editor: { width: editor.width, height: editor.height },
          stage: { width: bounds.width, height: bounds.height },
          bottomReserved: reserved,
          leftReserved: 0,
        }),
      );
    };
    updatePosition();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(updatePosition);
    observer?.observe(form);
    observer?.observe(stage);
    window.addEventListener("resize", updatePosition);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", updatePosition);
    };
  }, [annotation.position]);
  return (
    <form
      ref={formRef}
      className="chart-panel__annotation-input"
      data-overlay-surface=""
      style={{ left: position.left, top: position.top }}
      aria-label={annotation.tool === "text" ? t("输入文本内容") : t("输入标记内容")}
      onSubmit={(event) => {
        event.preventDefault();
        const note = value.trim();
        if (annotation.tool === "text" && !note) {
          onDiscard();
          return;
        }
        onSubmit(note);
      }}
    >
      <label>
        {annotation.tool === "text" ? t("文本内容") : t("标记内容")}
        <TextInput
          ref={inputRef}
          size="dense"
          value={value}
          placeholder={fallback}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              onCancel();
            }
          }}
        />
      </label>
      <Button type="button" size="dense" variant="quiet" onClick={onCancel}>
        {t("取消")}
      </Button>
      <Button type="submit" size="dense" variant="solid">
        {t("确定")}
      </Button>
    </form>
  );
}

export function ChartStage({ market, canvas, selection, annotation }: ChartPanelViewProps) {
  const t = useT();
  const discardRequest = annotation.discardRequest;
  const cancelDiscardRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (discardRequest) cancelDiscardRef.current?.focus();
  }, [discardRequest]);
  return (
    <div ref={canvas.stageRef} className="chart-panel__stage">
      <div
        ref={canvas.containerRef}
        className="chart-panel__canvas"
        role="application"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        aria-label={t(
          "{symbol} {timeframe} K线价格走势图（指针交互：点击图层可选中；工具在左侧工具轨与顶部命令条；聚焦后 Delete 删除选中、Ctrl+Z 撤销、H/T/R/F/M/X 选工具）",
          { symbol: market.symbol, timeframe: market.resolvedTimeframeLabel },
        )}
        onPointerDownCapture={(event) => event.currentTarget.focus()}
      />
      <OverlayPresence open={Boolean(discardRequest)}>
        {discardRequest ? (
          <div className="chart-panel__discard-confirm" data-overlay-surface="" role="alert">
            <span>{t("文本或标记尚未保存，确定放弃这次标注吗？")}</span>
            <div className="chart-panel__discard-confirm-actions">
              <Button ref={cancelDiscardRef} variant="quiet" size="dense" onClick={annotation.onCancelDiscard}>
                {t("继续")}
              </Button>
              <Button
                variant="danger-ghost"
                size="dense"
                onClick={() => annotation.onConfirmDiscard(discardRequest.tool)}
              >
                {discardRequest.tool ? t("放弃并切换") : t("放弃")}
              </Button>
            </div>
          </div>
        ) : null}
      </OverlayPresence>
      {selection.selectionMode ? (
        <div
          className="chart-panel__selection-layer"
          onPointerDown={selection.onPointerDown}
          onPointerMove={selection.onPointerMove}
          onPointerUp={selection.onPointerUp}
          onPointerCancel={selection.onPointerCancel}
        >
          {selection.selectionBox ? (
            <div
              className="chart-panel__selection-box"
              style={{
                left: Math.min(selection.selectionBox.startX, selection.selectionBox.endX),
                top: Math.min(selection.selectionBox.startY, selection.selectionBox.endY),
                width: Math.abs(selection.selectionBox.endX - selection.selectionBox.startX),
                height: Math.abs(selection.selectionBox.endY - selection.selectionBox.startY),
              }}
            />
          ) : null}
        </div>
      ) : null}
      <OverlayPresence open={Boolean(annotation.pending)}>
        {annotation.pending ? (
          <AnnotationInput
            annotation={annotation.pending}
            onSubmit={annotation.onSubmit}
            onCancel={annotation.onCancel}
            onDiscard={annotation.onDiscard}
          />
        ) : null}
      </OverlayPresence>
      {!canvas.emptyState ? (
        <ChartAxisControls
          yAxisMode={canvas.yAxisMode}
          onToggleLog={canvas.onToggleYAxisMode}
          onResetAuto={canvas.onResetYAxisAutoScale}
        />
      ) : null}
      {canvas.emptyState ? (
        <div
          className={`chart-panel__empty chart-panel__empty--${canvas.emptyState.tone}`}
          data-testid="chart-empty-state"
          role="status"
          aria-live="polite"
        >
          <strong>{canvas.emptyState.title}</strong>
          {canvas.emptyState.detail ? <p>{canvas.emptyState.detail}</p> : null}
        </div>
      ) : null}
    </div>
  );
}
