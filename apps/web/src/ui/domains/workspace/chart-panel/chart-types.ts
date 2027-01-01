import type { KLineData } from "klinecharts";

import type {
  ChartAssetKind,
  IndicatorId,
  MarketDataSource,
  LevelKind,
  WindowGapReason,
} from "@/generated/gateway-contracts";
import { INDICATOR_MAX_PARAM } from "@/generated/gateway-indicator-contracts";
import type { ErrorFact, MessageFact } from "@/ui/lib/gateway-client";

export type ReportOverlayProjectionKind = "observation_zone" | "entry" | "invalidation" | "target" | "condition";
type ReportOverlayProjectionSide = "long" | "short" | "none";
type ReportOverlayProjectionStatus = "pending" | "ignored";

/** 一条位读数（`GET /api/v1/market/symbol/{symbol}/facts` 的价位条目，逐字镜像网关响应模型）。 */
export interface MarketLevel {
  kind: LevelKind;
  price: string;
  /** 读数依据的那根 K 线（量分布 = 统计窗口末根）。 */
  time: string;
  /** 价值区 `rectangle` 的左右两锚（只对量分布族有值）。 */
  window_start: string | null;
  window_end: string | null;
  window_bars: number | null;
  value_area_pct: number | null;
  state: string | null;
}

/**
 * 面板 props 的空默认值：与这些类型同处，免得它们挤在面板里占地方。
 *
 * 必须是**同一份常量**（不是每处各写一个 `[]`）：每次渲染新给一份数组，会让预览那类
 * "依赖数组内容"的 effect 白跑一遍。
 */
export const EMPTY_ASSETS: ChartAsset[] = [];
export const EMPTY_PREFERENCES: ChartToolPreference[] = [];
export const EMPTY_SUGGESTIONS: ReportChartSuggestion[] = [];
export const EMPTY_RECOGNITION_PREVIEWS: RecognitionPreviewOverlay[] = [];
export const EMPTY_INSTANCES: ChartIndicatorInstance[] = [];
export const EMPTY_WINDOW_GAPS: ChartGapRun[] = [];

/** 这段缺口有没有网关声明覆盖：`declared` = 有；`undeclared` = 有声明但没覆盖它；`unverified` = 根本没有声明。 */
export type GapDeclarationState = "declared" | "undeclared" | "unverified";

/**
 * 一段缺口**游程**：首根缺失 K 线的开盘时间 + 根数 + 理由。
 *
 * `end` 是派生值（`start + (missing - 1) * intervalMs`），不单独存：单根缺口因此天然没有
 * "区间"可画。`segmentId` 是物理缺口的身份——同一段连续缺失按理由切成多条 run 时，
 * 它们共享一个 `segmentId`，触发胶囊按物理段计数。
 */
export type ChartGapRun =
  | {
      declaration: "declared";
      reason: WindowGapReason;
      start: string;
      missing: number;
      intervalMs: number;
      segmentId: string;
    }
  | {
      declaration: "undeclared" | "unverified";
      reason: null;
      start: string;
      missing: number;
      intervalMs: number;
      segmentId: string;
    };

export interface ChartPoint {
  ts: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  taker_buy_base_volume?: string | null;
}

export type ProphexKLineData = KLineData & {
  takerBuyVolume?: number;
};

export type ChartIndicatorKey = IndicatorId;

/**
 * 指标参数上界。
 *
 * 它不只约束指标本身：**预热根数 = 3 × 参数最大值**（见 `workspace-controller-utils` 的
 * `computeWarmupBars`），而窗口预算 = 400 + 预热 + 400（同文件的 `chartWindowBars`）。钳在 2000
 * 使窗口预算仍有界（≤ 6800 根）；这也远高于任何真实周期（内置默认最大是 CR 的 60）。
 *
 * 输入框与持久化读取**两处都要校验**：网关偏好是用户可手改的数据，而
 * `readIndicatorPreference` 本来就是"外部存储不可信"的既有防线。
 */
export const MAX_INDICATOR_PARAM = INDICATOR_MAX_PARAM;
/** 同时可见的副图上限：超过 4 个副图会把主蜡烛图挤压至不足可视区一半。 */
export const MAX_VISIBLE_SUB_PANES = 4;

export interface ChartIndicatorInstance {
  /** Unique instance id (used as the KLineCharts indicator id). */
  id: string;
  type: ChartIndicatorKey;
  /** Calculation params: MA/EMA = periods; BOLL = [period, deviation]; MACD = [fast, slow, signal]; VOL/OBV/PVT = [] when no params. */
  params: number[];
  /** 为 `false` 时暂时隐藏指标线条/副图但完整保留用户自定义参数。缺省视为 `true`。 */
  visible?: boolean;
  /** 用户拖拽调整后的副图高度（像素，钳制在 `64..240`）。 */
  paneHeight?: number;
}
/** 唯一一份保存状态类型：写侧队列与画布组件共用。 */
export type ChartAssetSaveState = "saving" | "saved" | "error" | "conflict";
export interface ChartAssetAnchor {
  time: string | null;
  price: string | null;
}
/** Confirms discarding an unsaved text/marker annotation. `tool` is the tool to switch to after discard, or null to keep the current tool. */
export interface AnnotationDiscardRequest {
  tool: ChartAssetKind | null;
}
/** 等待输入内容的文本/标记绘制，position 为输入浮层的像素坐标。 */
export type PendingAnnotation = {
  tool: "text" | "marker";
  draft: ChartAssetDraft;
  position: { x: number; y: number };
};
export interface ChartAssetDraft {
  kind: ChartAssetKind;
  anchors: ChartAssetAnchor[];
  style: Record<string, unknown>;
  note?: string | null;
  visibility_mode: "all" | "timeframe_restricted";
  visibility_timeframes: string[];
  visibility_start_at?: string | null;
  visibility_end_at?: string | null;
}
export interface ChartAsset extends ChartAssetDraft {
  asset_id: string;
  symbol: string;
  created_at: string;
  updated_at: string;
  deleted_at?: string | null;
  /** 服务器乐观并发版本；PATCH 时回传用于冲突检测，创建载荷不携带。 */
  version?: number;
}
/** ChartAsset 更新载荷：从 ChartAsset 提取的 ChartAssetDraft 字段集。 */
export type ChartAssetUpdatePayload = ChartAssetDraft;
export interface ChartToolPreference {
  tool: ChartAssetKind;
  style: Record<string, unknown>;
  updated_at: string;
}
export interface ReportChartSuggestion {
  report_id: string;
  suggestion_key: string;
  symbol: string;
  report_version: string;
  kind: ReportOverlayProjectionKind;
  side: ReportOverlayProjectionSide;
  object_kind: ChartAssetKind;
  anchors: ChartAssetAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  raw_value: Record<string, string | null>;
  status: ReportOverlayProjectionStatus;
  created_at: string;
  updated_at: string;
}

/** 该报告 + 方向不合成方案框：条件单未确认成交时，三档建议只按单线画。 */
export type PlanBoxSuppression = { reportId: string; side: "long" | "short" };

/** 研究坞「识别」面板投射到画布的只读虚线候选预览。 */
export interface RecognitionPreviewOverlay {
  item_id: string;
  kind: ChartAssetKind;
  anchors: ChartAssetAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  emphasized?: boolean;
}

/** 研究坞请求画布平滑定位至目标时间区间（若已在视野内则保持不动；带 assetId 时同步选中该图层）。 */
export interface ChartViewportFocusRequest {
  token: number;
  startMs: number;
  endMs: number;
  assetId?: string | null;
}

export interface ChartPanelDataProps {
  symbol: string;
  points: ChartPoint[];
  timeframe?: string;
  timeframeLabel?: string;
  /** points 对应的周期；与 timeframe 不一致时（周期切换的 1 帧窗口）不渲染旧数据。 */
  dataTimeframe?: string | null;
  /** points 自报的 symbol；与 symbol 一致时才允许播换标的的图表淡入。 */
  dataSymbol?: string | null;
  dataSource?: MarketDataSource;
  /** 这一次取 K 线的请求失败了：空态要说"这次没读到"，不能说"该周期没有行情"。 */
  loadFailed?: boolean;
  statusMessage?: string | null;
  noticeMessage?: MessageFact | null;
  /** 通知条那半的语气：失败句必须压过状态句。 */
  noticeTone?: "error" | "info";
  /**
   * 流状态那一档的措辞（`resolveChartStatusLabel` 的结果）。**它只在数据是 live、流没陈旧时**
   * 才轮到说话——徽章的判据是"载荷自报优先"：`cached` 压过一切连接状态。
   */
  streamStatusLabel?: string | null;
  /**
   * 当前是否走在**实时流**上（`market.streamStatus === "connected"`）。
   * 延迟徽章与"恢复实时"播报判的是这个语义值，不是 `snapshotLabel` 那句文案——
   * 判文案的表现是改一次措辞就把延迟检测静默关掉。
   */
  streamConnected?: boolean;
  /**
   * live 行情源是否可用（与后端 market_available 对齐）。
   * `null` = 还没有结论——首个响应到达之前既非可用也非不可用，据此不得断言任一结论。
   */
  marketAvailable?: boolean | null;
  isActive?: boolean;
  /** 右栏是否处于会话展开档；宽度过渡期间冻结图表 stage。 */
  railExpanded?: boolean;
  /** 右栏宽度 transitionend 的递增令牌，用来释放冻结。 */
  railTransitionEndToken?: number;
  language?: string;
  timezone?: string;
  isLoading?: boolean;
  isLoadingLevels?: boolean;
  /** 历史回补中：反馈层「回补中」用它，与"还有没有更早的数据"是两件事。 */
  isLoadingHistory?: boolean;
  /**
   * 用户**显式**要求回到最新（工具条那枚入口）：每次递增一次。它与滚到右缘同义，都落在"停在当下"上
   * ——差别只是谁来置那个标记（引擎自己在 `getBars` 的 backward 分支，这一支由这里置）。
   * 不能用"窗口变新了"去猜：数据在浏览态落地也可能是前插或补拉。
   */
  returnToLatestToken?: number;
  /** 从设置页下载历史返回工作台时递增，解锁引擎 forward 历史加载门而不跳动当前视口。 */
  historyUnlockToken?: number;
  /** 指标预热缺口（>0 = 这段历史不足，预热必然不全）：反馈层据此给一句可见说明。 */
  warmupShortfall?: number;
  streamLastEventAt?: string | null;
  /** 当前窗口已对账出的 K 线缺口：控制栏以摘要胶囊呈现，点击展开分段明细，不在画布上常驻遮挡。 */
  windowGaps?: ChartGapRun[];
  /** 实时源不可用或处于快照降级时，`pending_fill` 缺口如实说明待实时行情恢复后自动补齐。 */
  gapSourceUnavailable?: boolean;
  /** 外层已渲染常驻市场状态读数（如 `WorkspaceMarketToolbar`）时，画布内不重复渲染常驻来源徽章。 */
  suppressPersistentSourceBadge?: boolean;
}

export interface ChartPanelObjectsProps {
  assets?: ChartAsset[];
  preferences?: ChartToolPreference[];
  onCreateAsset?: (draft: ChartAssetDraft) => void;
  /** 非手势的整对象更新（样式/备注/锁定/可见性等）。 */
  onUpdateAsset?: (asset: ChartAsset) => void;
  /**
   * 一次拖动/缩放手势**结束时**调用（点一下没拖动不会触发）。
   *
   * 只带 id 与最终锚点：版本与持久化基线由调用方从当前模型取——手势期间模型不被预览
   * 改写，不会出现"拿预览副本跟最终位置比，结果相等而静默不保存"。
   */
  onCommitMove?: (assetId: string, anchors: ChartAssetAnchor[]) => void;
  onDeleteAsset?: (assetId: string) => void;
  onDeleteAssets?: (assetIds: string[]) => void;
  onSavePreference?: (tool: ChartAssetKind, style: Record<string, unknown>) => void;
  onUndo?: () => void;
  onRedo?: () => void;
  canUndo?: boolean;
  canRedo?: boolean;
  onRetrySave?: () => void;
  /** 「重试保存」这一下在飞：那枚按钮据此进入"重试中…"并按住。 */
  retryingSave?: boolean;
  saveError?: ErrorFact | null;
  /** Per-object persistence state for the selected layer action surface. */
  assetSaveStates?: Record<string, ChartAssetSaveState>;
}

export interface ChartPanelIndicatorsProps {
  indicatorInstances?: ChartIndicatorInstance[];
  onIndicatorsChange?: (instances: ChartIndicatorInstance[]) => void;
  suggestions?: ReportChartSuggestion[];
  /** 选中方案的框：非空时优先于 `suggestions` 画框；为空时退回建议。 */
  planBoxSuggestions?: ReportChartSuggestion[];
  /** 条件单未确认成交的方向：不把该报告+方向的建议合成框，三档仍按单线画。 */
  planBoxSuppression?: PlanBoxSuppression | null;
  /** 研究坞「识别」面板的只读虚线预览列表。 */
  recognitionPreviews?: RecognitionPreviewOverlay[];
}

export interface ChartPanelInteractionProps {
  /**
   * 视口是否停在最右（最新的那一根在屏内）：**跟随 / 浏览两态唯一的判据**。
   * 由运行时按引擎自己的坐标上报，工作台那侧据此说「实时」/「跟随已暂停」并决定要不要整窗刷新。
   */
  onViewportFollowingChange?: (atLatest: boolean) => void;
  /** 点击识别项或「已在画布」时的智能视口寻址与图层选中令牌。 */
  viewportFocusRequest?: ChartViewportFocusRequest | null;
  /**
   * 往左取一段更早的历史（用户滚到左边缘时，由 klinecharts 的 forward 加载触发）。
   * 返回这次新增的点（不含边界那一根）与是否还有更早的数据。
   */
  onLoadOlderBars?: () => Promise<{ points: ChartPoint[]; hasMore: boolean }>;
  /**
   * 窗口右端之外还有更新的 K 线（用户正在浏览历史）：klinecharts 右边缘的回补门据此开关，
   * 关着时往右拖到边缘不会有人来问，"回到最新"就断了。
   */
  hasNewerBars?: boolean;
  /** 深度左滑超出窗口预算后裁掉了右端 K 线：当前窗口末根仍是历史切片而非实时当下。 */
  hasTrimmedRightEdge?: boolean;
  /** 回到最新：右边缘请求时重载最新窗口（整窗换掉，不是增量回补）。 */
  onLoadNewerBars?: (onSettled?: () => void) => void;
  /** 从缺口明细浮层底部就地打开本地行情库管理弹窗。 */
  onOpenMarketData?: () => void;
}

export interface ChartPanelProps {
  data: ChartPanelDataProps;
  objects?: ChartPanelObjectsProps;
  indicators?: ChartPanelIndicatorsProps;
  interaction?: ChartPanelInteractionProps;
}
export interface ParsedChartPoint {
  ts: string;
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  takerBuyVolume?: number;
}
