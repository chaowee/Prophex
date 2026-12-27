import { useEffect, useRef } from "react";
import { X } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { LOCKED_DELETE_NOTICE } from "./chart-labels";
import { MENU_SURFACE_SELECTOR } from "./chart-panel-overlays";
import { TOOL_META } from "./chart-tool-meta";
import type { ChartAsset } from "./chart-types";
import { useAnchoredOverlayPosition } from "./use-anchored-overlay-position";
import { isAlertableAsset } from "./use-selected-asset-alert";

type Props = {
  object: ChartAsset;
  /** 右键落点（图表区局部像素）；取不到坐标时退到右上角，与另两处菜单同一个钩子的行为一致。 */
  anchor: { x: number; y: number } | null;
  alertArmed?: boolean;
  onToggleAlert?: () => void;
  onOpenEditor: () => void;
  onToggleLock: () => void;
  onDuplicate: () => void;
  onDelete: () => void;
  onClose: () => void;
};

/**
 * 右键一条图层 → 就地菜单（属性 / 锁定·解锁 / 复制 / 删除）。
 *
 * 它存在的**第一个理由是挡住库的默认行为**：klinecharts 的 `_figureMouseRightClickEvent` 在
 * `onRightClick` 没被 preventDefault 时会 `removeOverlay`，那条路径**不读 `overlay.lock`**，
 * 应用也收不到任何通知（见 `overlayValue` 里 `onRightClick` 的注释）。接管之后顺理成章地
 * 做成 TV 那样的一处菜单，而不是"右键什么都不发生"。
 *
 * 四条动作全部复用 `use-chart-panel-object-actions` 里已有的那几支，不新写业务：锁定态下
 * 「锁定」变成「解锁」，而「删除」与工具条上那一枚同一口径——点了会说明"请先解锁后删除"，
 * 不靠置灰让用户猜。
 */
export function ChartAssetContextMenu({
  object,
  anchor,
  alertArmed = false,
  onToggleAlert,
  onOpenEditor,
  onToggleLock,
  onDuplicate,
  onDelete,
  onClose,
}: Props) {
  const t = useT();
  const { position, ref } = useAnchoredOverlayPosition({ anchor, surfaceSelector: MENU_SURFACE_SELECTOR });
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const locked = object.style.locked === true;

  useEffect(() => {
    returnFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const firstAction = ref.current?.querySelector<HTMLButtonElement>(".chart-panel__object-menu-actions button");
    firstAction?.focus();
    return () => {
      if (returnFocusRef.current?.isConnected) {
        returnFocusRef.current.focus();
      }
    };
  }, [ref]);
  return (
    <div
      ref={ref}
      className="chart-panel__object-menu"
      data-overlay-surface=""
      // 与候选菜单同形：一组 Tab 可达的按钮，不是方向键导航的 ARIA 菜单。
      role="group"
      aria-label={t("图层操作菜单")}
      style={{ left: position.left, top: position.top }}
    >
      <div className="chart-panel__object-menu-head">
        <strong>{t(TOOL_META[object.kind].label)}</strong>
        <button type="button" aria-label={t("关闭图层菜单")} onClick={onClose}>
          <X aria-hidden="true" size={12} />
        </button>
      </div>
      <div className="chart-panel__object-menu-actions">
        <button type="button" onClick={onOpenEditor}>
          {t("属性…")}
        </button>
        {isAlertableAsset(object) && onToggleAlert ? (
          <button type="button" onClick={onToggleAlert}>
            {alertArmed ? t("取消触价提醒") : t("设防触价提醒")}
          </button>
        ) : null}
        <button type="button" onClick={onToggleLock}>
          {locked ? t("解锁") : t("锁定")}
        </button>
        <button type="button" onClick={onDuplicate}>
          {t("复制")}
        </button>
        <button type="button" title={locked ? t(LOCKED_DELETE_NOTICE) : undefined} onClick={onDelete}>
          {t("删除")}
        </button>
      </div>
    </div>
  );
}
