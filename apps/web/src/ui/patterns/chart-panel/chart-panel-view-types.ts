import type { PointerEvent, RefObject } from "react";

import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartFeedbackModel } from "./chart-feedback";
import type { ChartMagnetMode, ChartToolDrawerId, ChartYAxisMode } from "./chart-layers-hidden";
import type {
  AnnotationDiscardRequest,
  ChartAsset,
  ChartAssetDraft,
  ChartAssetSaveState,
  ChartGapRun,
  ChartIndicatorInstance,
} from "./chart-types";

export type ChartTool = ChartAssetKind;

/** 控制栏浮层的关闭原因：按 Escape 要把焦点还给触发器，点击别处则不该抢走焦点。 */
export type ChartPopoverDismissReason = "escape" | "outside";

export interface ChartPanelMarketProps {
  symbol: string;
  timeframe: string;
  resolvedTimeframeLabel: string;
  /** 图表时区：缺口弹层的时刻与坐标轴一致，不用浏览器本地时区。 */
  timezone: string;
  indicatorInstances: ChartIndicatorInstance[];
  onIndicatorsChange?: (instances: ChartIndicatorInstance[]) => void;
  windowGaps: ChartGapRun[];
  gapSourceUnavailable: boolean;
  streamConnected?: boolean;
  onOpenMarketData?: () => void;
}

export interface ChartPanelCanvasProps {
  activeTool: ChartTool | null;
  containerRef: RefObject<HTMLDivElement | null>;
  /** 展开/收起右栏时冻结图表 stage 宽度，避免 canvas 逐帧 resize。 */
  stageRef: RefObject<HTMLDivElement | null>;
  emptyState: { detail: string | null; title: string; tone: string } | null;
  magnetMode: ChartMagnetMode;
  onToggleMagnetMode: () => void;
  lockDrawing: boolean;
  onToggleLockDrawing: () => void;
  rememberedDrawerTools: Partial<Record<ChartToolDrawerId, ChartTool>>;
  onCreateAsset: (tool: ChartTool) => void;
  onClearCanvas: () => void;
  onUndo?: () => void;
  onRedo?: () => void;
  canUndo: boolean;
  canRedo: boolean;
  yAxisMode: ChartYAxisMode;
  onToggleYAxisMode: () => void;
  onResetYAxisAutoScale: () => void;
}

export interface ChartPanelLayersProps {
  /** 图层整体收拾起来了：隐藏时未保留的建议预览一起收——清场是它的唯一语义。 */
  layersHidden: boolean;
  /** 控制栏那枚按钮 `title` 里的总数。 */
  layerCount: number;
  assets: ChartAsset[];
  hasAssets: boolean;
  onToggleLayersHidden: () => void;
  onLocateAsset: (asset: ChartAsset) => void;
  onToggleAssetHidden: (asset: ChartAsset) => void;
  onToggleAssetLock: (asset: ChartAsset) => void;
  onDeleteAssetItem: (asset: ChartAsset) => void;
}

export interface ChartPanelSelectionProps {
  selectionMode: boolean;
  selectionBox: {
    startX: number;
    startY: number;
    endX: number;
    endY: number;
  } | null;
  hasSelection: boolean;
  onToggleSelection: () => void;
  onPointerDown: (event: PointerEvent<HTMLDivElement>) => void;
  onPointerMove: (event: PointerEvent<HTMLDivElement>) => void;
  onPointerUp: (event: PointerEvent<HTMLDivElement>) => void;
  onPointerCancel: (event: PointerEvent<HTMLDivElement>) => void;
  onDeleteSelected: () => void;
}

export interface ChartPanelSelectedAssetProps {
  asset: ChartAsset | null;
  saveState: ChartAssetSaveState | null;
  alertArmed?: boolean;
  onToggleAlert?: () => void;
  toolbarAnchor: { x: number; y: number } | null;
  /** 图层右键菜单的像素锚点（`null` = 没有菜单）；菜单内容是选中图层的上下文动作。 */
  menuAnchor: { x: number; y: number } | null;
  onCloseMenu: () => void;
  onClearContext: () => void;
  /** 打开选中图层的编辑浮层（备注/颜色/线型）。 */
  onOpenEditor: () => void;
  onDuplicate: () => void;
  onToggleLock: () => void;
  onToggleTimeframeScope: () => void;
  onDelete: () => void;
}

export interface ChartPanelAnnotationProps {
  pending: {
    tool: "text" | "marker";
    draft: ChartAssetDraft;
    position: { x: number; y: number };
  } | null;
  discardRequest: AnnotationDiscardRequest | null;
  onConfirmDiscard: (tool: ChartAssetKind | null) => void;
  onCancelDiscard: () => void;
  onSubmit: (note: string) => void;
  onCancel: () => void;
  /** 不经放弃确认直接清掉在途标注：只给"没有草稿可失"的场合用（空文本提交）。 */
  onDiscard: () => void;
}

export interface ChartPanelFeedbackProps {
  model: ChartFeedbackModel;
  /** 一次性反馈消息到期或用户关闭后回调：让拥有它的状态清掉，而不是只藏起来。 */
  onDismiss?: (id: string) => void;
}

export interface ChartPanelViewProps {
  market: ChartPanelMarketProps;
  canvas: ChartPanelCanvasProps;
  layers: ChartPanelLayersProps;
  selection: ChartPanelSelectionProps;
  selectedAsset: ChartPanelSelectedAssetProps;
  annotation: ChartPanelAnnotationProps;
  feedback: ChartPanelFeedbackProps;
}
