import type { PointerEvent, RefObject } from "react";

import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartFeedbackModel } from "./chart-feedback";
import type { ChartMagnetMode, ChartToolDrawerId, ChartYAxisMode } from "./chart-layers-hidden";
import type {
  AnnotationDiscardRequest,
  ChartIndicatorInstance,
  ChartAsset,
  ChartAssetDraft,
  ChartGapRun,
  ChartAssetSaveState,
} from "./chart-types";

export type ChartTool = ChartAssetKind;

/** 控制栏浮层的关闭原因：按 Escape 要把焦点还给触发器，点击别处则不该抢走焦点。 */
export type ChartPopoverDismissReason = "escape" | "outside";

export interface ChartPanelViewProps {
  feedback: ChartFeedbackModel;
  activeTool: ChartTool | null;
  containerRef: RefObject<HTMLDivElement | null>;
  /** 展开/收起右栏时冻结图表 stage 宽度，避免 canvas 逐帧 resize。 */
  stageRef: RefObject<HTMLDivElement | null>;
  emptyState: { detail: string | null; title: string; tone: string } | null;
  indicatorInstances: ChartIndicatorInstance[];
  windowGaps: ChartGapRun[];
  gapSourceUnavailable: boolean;
  streamConnected?: boolean;
  /** 图表时区：缺口弹层的时刻与坐标轴一致，不用浏览器本地时区。 */
  timezone: string;
  /** 打开选中图层的编辑浮层（备注/颜色/线型）。 */
  onOpenAssetEditor: () => void;
  /** 图层整体收拾起来了：隐藏时未保留的建议预览一起收——清场是它的唯一语义。 */
  layersHidden: boolean;
  /** 控制栏那枚按钮 `title` 里的总数。 */
  layerCount: number;
  assets: ChartAsset[];
  timeframe: string;
  onToggleLayersHidden: () => void;
  onLocateAsset: (asset: ChartAsset) => void;
  onToggleAssetHidden: (asset: ChartAsset) => void;
  onToggleAssetLock: (asset: ChartAsset) => void;
  onDeleteAssetItem: (asset: ChartAsset) => void;
  magnetMode: ChartMagnetMode;
  onToggleMagnetMode: () => void;
  lockDrawing: boolean;
  onToggleLockDrawing: () => void;
  rememberedDrawerTools: Partial<Record<ChartToolDrawerId, ChartTool>>;
  onToggleSelectedAssetTimeframeScope: () => void;
  selectionMode: boolean;
  selectionBox: {
    startX: number;
    startY: number;
    endX: number;
    endY: number;
  } | null;
  hasSelection: boolean;
  hasAssets: boolean;
  onCreateAsset: (tool: ChartTool) => void;
  onIndicatorsChange?: (instances: ChartIndicatorInstance[]) => void;
  onToggleSelection: () => void;
  onSelectionPointerDown: (event: PointerEvent<HTMLDivElement>) => void;
  onSelectionPointerMove: (event: PointerEvent<HTMLDivElement>) => void;
  onSelectionPointerUp: (event: PointerEvent<HTMLDivElement>) => void;
  onSelectionPointerCancel: (event: PointerEvent<HTMLDivElement>) => void;
  onDeleteSelected: () => void;
  onClearCanvas: () => void;
  onUndo?: () => void;
  onRedo?: () => void;
  canUndo: boolean;
  canRedo: boolean;
  resolvedTimeframeLabel: string;
  selectedAsset: ChartAsset | null;
  selectedAssetSaveState: ChartAssetSaveState | null;
  selectedAssetAlertArmed?: boolean;
  onToggleSelectedAssetAlert?: () => void;
  assetToolbarAnchor: { x: number; y: number } | null;
  /** 图层右键菜单的像素锚点（`null` = 没有菜单）；菜单内容是 `selectedAsset` 的四项动作。 */
  assetMenuAnchor: { x: number; y: number } | null;
  onCloseAssetMenu: () => void;
  onDuplicateSelectedAsset: () => void;
  onToggleSelectedAssetLock: () => void;
  onDeleteSelectedAsset: () => void;
  onClearAssetContext: () => void;
  /** 一次性反馈消息到期后回调：让拥有它的状态清掉，而不是只藏起来（否则会复活）。 */
  onFeedbackDismiss?: (id: string) => void;
  pendingAnnotation: {
    tool: "text" | "marker";
    draft: ChartAssetDraft;
    position: { x: number; y: number };
  } | null;
  annotationDiscardRequest: AnnotationDiscardRequest | null;
  onConfirmDiscardAnnotation: (tool: ChartAssetKind | null) => void;
  onCancelDiscardAnnotation: () => void;
  onSubmitAnnotation: (note: string) => void;
  onCancelAnnotation: () => void;
  /** 不经放弃确认直接清掉在途标注：只给"没有草稿可失"的场合用（空文本提交）——
      Esc 与「取消」仍走确认，因为那里护的是用户已经打出的字。 */
  onDiscardAnnotation: () => void;
  yAxisMode: ChartYAxisMode;
  onToggleYAxisMode: () => void;
  onResetYAxisAutoScale: () => void;
  symbol: string;
}
