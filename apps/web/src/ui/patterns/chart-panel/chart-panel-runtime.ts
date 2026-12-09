import { type KLineData, type Overlay, type OverlayEvent, type OverlayMode } from "klinecharts";
import type { MutableRefObject } from "react";

import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

import type { ChartTool } from "./chart-panel-view-types";
import { toKlineOverlayStyles } from "./drawing-style";
import type { ChartAssetKind, IndicatorGroup } from "@/generated/gateway-contracts";
import { INDICATOR_CATALOG } from "@/generated/gateway-indicator-contracts";
import type {
  ChartIndicatorInstance,
  ChartIndicatorKey,
  ChartAsset,
  ChartAssetAnchor,
  ChartAssetUpdatePayload,
  ReportChartSuggestion,
} from "./chart-types";
import type { normalizeChartPoints } from "./chart-utils";

import { TOOL_META } from "./chart-tool-meta";
import { validateIndicatorParams } from "./indicator-param-schema";

export const TOOL_TO_OVERLAY: Record<ChartTool, string> = Object.fromEntries(
  Object.entries(TOOL_META).map(([kind, meta]) => [kind, meta.overlayName]),
) as Record<ChartTool, string>;

/**
 * 资产的画法只由 `kind` 决定：报告建议不再落图，手画与识别资产共用同一套图元。
 */
export function overlayNameForAsset(asset: ChartAsset): string {
  return TOOL_TO_OVERLAY[asset.kind];
}

/** 同上，给"还没被留下的预览"那一路用（预览手上只有建议本身，没有对象）。 */
export function overlayNameForSuggestion(suggestion: Pick<ReportChartSuggestion, "kind" | "object_kind">): string {
  return suggestion.kind === "observation_zone" && suggestion.object_kind === "rectangle"
    ? "prophexPriceBand"
    : TOOL_TO_OVERLAY[suggestion.object_kind];
}

export const TOOL_REQUIRED_ANCHORS: Record<ChartAssetKind, number> = Object.fromEntries(
  Object.entries(TOOL_META).map(([kind, meta]) => [kind, meta.requiredAnchors]),
) as Record<ChartAssetKind, number>;

export const TOOL_DRAWING_INSTRUCTIONS: Record<ChartAssetKind, string> = Object.fromEntries(
  Object.entries(TOOL_META).map(([kind, meta]) => [kind, meta.instruction]),
) as Record<ChartAssetKind, string>;

interface IndicatorCatalogEntry extends IndicatorEngineEntry {
  group: IndicatorGroup;
  isStack: boolean;
}

interface IndicatorEngineEntry {
  /** KLineCharts built-in name or custom Prophex registered indicator name. */
  name: string;
  /** Optional display name shown in the UI; falls back to `name`. */
  label?: string;
  paneId?: string;
}

/** 只有引擎名与 pane 是画布侧的真实配置；分组、主副图与默认参数都从生成目录派生。 */
const INDICATOR_ENGINE: Record<ChartIndicatorKey, IndicatorEngineEntry> = {
  ma: { name: "MA", paneId: "candle_pane" },
  ema: { name: "prophexEma", label: "EMA", paneId: "candle_pane" },
  sma: { name: "prophexSma", label: "SMA", paneId: "candle_pane" },
  vwap: { name: "prophexVwap", label: "VWAP", paneId: "candle_pane" },
  boll: { name: "prophexBoll", label: "BOLL", paneId: "candle_pane" },
  kc: { name: "prophexKc", label: "KC", paneId: "candle_pane" },
  dc: { name: "prophexDc", label: "DC", paneId: "candle_pane" },
  ichimoku: { name: "prophexIchimoku", label: "Ichimoku", paneId: "candle_pane" },
  sar: { name: "prophexSar", label: "SAR", paneId: "candle_pane" },
  bbi: { name: "BBI", paneId: "candle_pane" },
  superTrend: { name: "prophexSuperTrend", label: "SuperTrend", paneId: "candle_pane" },
  atr: { name: "prophexAtr", label: "ATR" },
  dmi: { name: "prophexDmi", label: "DMI" },
  trix: { name: "TRIX" },
  dma: { name: "DMA" },
  macd: { name: "prophexMacd", label: "MACD" },
  rsi: { name: "prophexRsi", label: "RSI" },
  stochRsi: { name: "prophexStochRsi", label: "StochRSI" },
  mfi: { name: "prophexMfi", label: "MFI" },
  kdj: { name: "prophexKdj", label: "KDJ" },
  cci: { name: "prophexCci", label: "CCI" },
  wr: { name: "WR" },
  bias: { name: "BIAS" },
  roc: { name: "ROC" },
  mtm: { name: "MTM" },
  psy: { name: "PSY" },
  cr: { name: "prophexCr", label: "CR" },
  brar: { name: "prophexBrar", label: "BRAR" },
  emv: { name: "prophexEmv", label: "EMV" },
  ao: { name: "prophexAo", label: "AO" },
  volume: { name: "VOL" },
  cvd: { name: "prophexCvd", label: "CVD" },
  obv: { name: "prophexObv", label: "OBV" },
  vr: { name: "VR" },
  pvt: { name: "prophexPvt", label: "PVT" },
};

export const INDICATOR_CONFIG: Record<ChartIndicatorKey, IndicatorCatalogEntry> = Object.fromEntries(
  INDICATOR_CATALOG.map((entry) => [
    entry.id,
    {
      ...INDICATOR_ENGINE[entry.id],
      group: entry.group,
      isStack: entry.pane === "main",
    },
  ]),
) as Record<ChartIndicatorKey, IndicatorCatalogEntry>;

export const INDICATOR_GROUPS: Array<{ id: IndicatorGroup; label: string }> = [
  { id: "trend", label: "趋势" },
  { id: "oscillator", label: "震荡" },
  { id: "volume", label: "量能" },
];

/** 各指标的默认参数：由 `shared_constants.json` 生成的 `INDICATOR_CATALOG` 单源派生。 */
export const DEFAULT_INDICATOR_PARAMS: Record<ChartIndicatorKey, number[]> = Object.fromEntries(
  INDICATOR_CATALOG.map((entry) => [entry.id, [...entry.default_params]]),
) as Record<ChartIndicatorKey, number[]>;

export function instanceShortName(instance: ChartIndicatorInstance): string {
  const config = INDICATOR_CONFIG[instance.type];
  const base = config.label ?? config.name;
  return instance.params.length > 0 ? `${base}(${instance.params.join(",")})` : base;
}

/**
 * 指标画在哪：主图叠在 K 线上，副图各占一块高度。
 *
 * 这是**后果**，不是分类——所以它只用在展示上（条目标记、已启用构成），
 * 不参与分组：找指标是按功能找的，而主副图决定的是"点下去图会怎么变"。
 */
export function indicatorPane(instance: ChartIndicatorInstance): "main" | "sub" {
  return INDICATOR_CONFIG[instance.type].isStack ? "main" : "sub";
}

/** 已启用指标的主/副图构成（「已启用（5）· 主图 2 / 副图 3」用）。 */
export function countIndicatorPanes(instances: ChartIndicatorInstance[]): { main: number; sub: number } {
  return instances.reduce(
    (counts, instance) => {
      counts[indicatorPane(instance)] += 1;
      return counts;
    },
    { main: 0, sub: 0 },
  );
}

/** 当前实际占高度的可见副图数量（`visible === false` 的暂隐副图不占高度）。 */
export function countVisibleSubPanes(instances: ChartIndicatorInstance[]): number {
  return instances.filter((instance) => indicatorPane(instance) === "sub" && instance.visible !== false).length;
}

export function makeIndicatorInstance(type: ChartIndicatorKey, id: string): ChartIndicatorInstance {
  return { id, type, params: [...DEFAULT_INDICATOR_PARAMS[type]] };
}

/** 一个指标类型只保留一个实例（类型即开关，不允许叠加多组）。保留首个出现的实例。 */
export function dedupeIndicatorInstances(instances: ChartIndicatorInstance[]): ChartIndicatorInstance[] {
  const seen = new Set<ChartIndicatorKey>();
  return instances.filter((instance) => {
    if (seen.has(instance.type)) return false;
    seen.add(instance.type);
    return true;
  });
}

/**
 * 切换某类型的启用状态（指标浮层里点击条目即增删，与旧的快捷按钮同一套语义）。
 * 类型即开关：不存在就是加一个默认实例，已存在就把它整体移除——不产生第二组参数。
 */
export function toggleIndicatorType(
  instances: ChartIndicatorInstance[],
  type: ChartIndicatorKey,
  nextId: string,
): ChartIndicatorInstance[] {
  return instances.some((instance) => instance.type === type)
    ? instances.filter((instance) => instance.type !== type)
    : [...instances, makeIndicatorInstance(type, nextId)];
}

/** 指标实例的本地 id：`crypto.randomUUID` 缺席时（非安全上下文）也要能给出一个。 */
function indicatorInstanceId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `indicator-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function defaultIndicatorPreference(): ChartIndicatorInstance[] {
  return [makeIndicatorInstance("volume", indicatorInstanceId())];
}

function parseIndicatorPreference(value: unknown): ChartIndicatorInstance[] | null {
  if (!Array.isArray(value)) return null;
  // 显式空数组表示"用户清空了全部指标"，保持为空，不回落默认指标。
  if (value.length === 0) return [];
  const instances = value
    .map((item): ChartIndicatorInstance | null => {
      if (typeof item !== "object" || item === null) return null;
      const record = item as {
        id?: unknown;
        type?: unknown;
        params?: unknown;
        visible?: unknown;
        paneHeight?: unknown;
      };
      if (typeof record.id !== "string" || typeof record.type !== "string" || !(record.type in INDICATOR_CONFIG)) {
        return null;
      }
      if (!Array.isArray(record.params)) return null;
      const key = record.type as ChartIndicatorKey;
      const check = validateIndicatorParams(
        key,
        record.params.filter((entry): entry is number => typeof entry === "number"),
      );
      if (!check.ok || check.params.length !== record.params.length) return null;
      const next: ChartIndicatorInstance = { id: record.id, type: key, params: check.params };
      if (record.visible === false) next.visible = false;
      if (typeof record.paneHeight === "number" && Number.isFinite(record.paneHeight)) {
        next.paneHeight = Math.min(240, Math.max(64, Math.round(record.paneHeight)));
      }
      return next;
    })
    .filter((item): item is ChartIndicatorInstance => item !== null);
  return instances.length > 0 ? dedupeIndicatorInstances(instances) : null;
}

function resolveIndicatorPreference(raw: unknown): ChartIndicatorInstance[] {
  return raw !== undefined
    ? (parseIndicatorPreference(raw) ?? defaultIndicatorPreference())
    : defaultIndicatorPreference();
}

/** 读指标偏好：从网关界面偏好快照读取，缺失时回落默认实例。 */
export function readIndicatorPreference(): ChartIndicatorInstance[] {
  return resolveIndicatorPreference(readUiPreferenceRaw("chart_indicators"));
}

export function useIndicatorPreference(): ChartIndicatorInstance[] {
  return useUiPreference("chart_indicators", resolveIndicatorPreference);
}

export function writeIndicatorPreference(instances: ChartIndicatorInstance[]): void {
  writeUiPreference("chart_indicators", instances, { userInitiated: true });
}

export interface IndicatorSpecPayload {
  type: ChartIndicatorKey;
  params: number[];
}

/** 提取画布当前可见的指标规格（已暂隐项不送入分析与核对）。 */
export function visibleIndicatorSpecs(instances: readonly ChartIndicatorInstance[]): IndicatorSpecPayload[] {
  return dedupeIndicatorInstances([...instances])
    .filter((instance) => instance.visible !== false)
    .map((instance) => ({ type: instance.type, params: [...instance.params] }));
}

export function formatIndicatorSpecLabel(spec: { type: ChartIndicatorKey; params: readonly number[] }): string {
  const config = INDICATOR_CONFIG[spec.type];
  const base = config?.label ?? config?.name ?? spec.type;
  return spec.params.length > 0 ? `${base}(${spec.params.join(",")})` : base;
}

export function toChartAssetDraft(asset: ChartAsset): ChartAssetUpdatePayload {
  return {
    kind: asset.kind,
    anchors: asset.anchors,
    style: asset.style,
    note: asset.note,
    visibility_mode: asset.visibility_mode,
    visibility_timeframes: asset.visibility_timeframes,
    visibility_start_at: asset.visibility_start_at,
    visibility_end_at: asset.visibility_end_at,
  };
}

type OverlayValueHandlers = {
  onSelect: () => void;
  /** 按下（尚未移动）：记录这次手势的基线。 */
  onPressStart: (overlay: Overlay) => void;
  onMoving: (overlay: Overlay) => void;
  onMoveEnd: (overlay: Overlay) => void;
  onContextMenu: (anchor: { x: number; y: number }) => void;
  onInteract: () => void;
};

export function overlayValue(asset: ChartAsset, handlers: OverlayValueHandlers, mode?: OverlayMode) {
  return {
    id: asset.asset_id,
    name: overlayNameForAsset(asset),
    ...(mode ? { mode } : {}),
    points: toOverlayPoints(asset.anchors),
    styles: toKlineOverlayStyles(asset.style),
    extendData: { note: asset.note ?? "", assetId: asset.asset_id },
    lock: asset.style.locked === true,
    // 三个"用户动了这条图层"的入口各报一次：调用方拿它区分"点的是图层"与"点的是空白画布"。
    onSelected: () => {
      handlers.onInteract();
      handlers.onSelect();
    },
    onClick: () => {
      handlers.onInteract();
      handlers.onSelect();
    },
    // 按下/移动/松开三态分开报：松手时拿到的最终锚点必须与**按下时**的基线比，
    // 不能与同步 effect 推回来的模型副本比（见 use-overlay-move 的约定）。
    onPressedMoveStart: ({ overlay }: { overlay: Overlay }) => {
      handlers.onInteract();
      handlers.onPressStart(overlay);
    },
    onPressedMoving: ({ overlay }: { overlay: Overlay }) => handlers.onMoving(overlay),
    onPressedMoveEnd: ({ overlay }: { overlay: Overlay }) => {
      handlers.onInteract();
      handlers.onMoveEnd(overlay);
    },
    // 库的默认右键行为是**删掉这条 overlay**（`dist/umd/klinecharts.js` 的 `_figureMouseRightClickEvent`：
    // 没被 preventDefault 就 `removeOverlay`），而且那条路径**不读 `overlay.lock`**——锁定在这里挡不住，
    // 应用侧也收不到任何通知（签名没变 ⇒ 不会重画，图层计数与撤销栈都还当它存在）。
    // 所以右键由我们接管：先 preventDefault，再把锚点交给应用去开对象菜单。
    onRightClick: (event: OverlayEvent<unknown>) => {
      event.preventDefault?.();
      if (typeof event.x === "number" && typeof event.y === "number")
        handlers.onContextMenu({ x: event.x, y: event.y });
    },
  };
}

/** 单个锚点可用：同时携带可解析的时间与价格。 */
export function isAnchorValid(anchor: ChartAssetAnchor): boolean {
  return (
    Boolean(anchor.time) &&
    Number.isFinite(Date.parse(anchor.time!)) &&
    Boolean(anchor.price) &&
    Number.isFinite(Number(anchor.price))
  );
}

/** 将单个锚点转换为 KLineCharts 坐标点；无效锚点返回 null。 */
export function toOverlayPoint(anchor: ChartAssetAnchor): { timestamp: number; value: number } | null {
  const timestamp = anchor.time ? Date.parse(anchor.time) : Number.NaN;
  const value = anchor.price ? Number(anchor.price) : Number.NaN;
  return Number.isFinite(timestamp) && Number.isFinite(value) ? { timestamp, value } : null;
}

export function toOverlayPoints(anchors: ChartAssetAnchor[]) {
  return anchors.flatMap((anchor) => {
    const point = toOverlayPoint(anchor);
    return point ? [point] : [];
  });
}

export function formatAnchorPrice(value: number, pricePrecision?: number): string {
  if (pricePrecision !== undefined && Number.isFinite(pricePrecision)) {
    const digits = Math.min(10, Math.max(0, Math.round(pricePrecision)));
    return value
      .toFixed(digits)
      .replace(/(\.\d*?[1-9])0+$/, "$1")
      .replace(/\.0+$/, "");
  }
  const raw = String(value);
  if (/[eE]/.test(raw)) {
    return (
      value
        .toFixed(10)
        .replace(/(\.\d*?[1-9])0+$/, "$1")
        .replace(/\.0+$/, "") || "0"
    );
  }
  return raw;
}

export function toAnchors(points: Overlay["points"], pricePrecision?: number): ChartAssetAnchor[] {
  return points.flatMap((point) =>
    Number.isFinite(point.timestamp) && Number.isFinite(point.value) && point.value! > 0
      ? [{ time: new Date(point.timestamp!).toISOString(), price: formatAnchorPrice(point.value!, pricePrecision) }]
      : [],
  );
}

/**
 * 锚点是否等价。
 *
 * 必须按**语义**比较，不能比字符串：客户端把图表坐标转成锚点时产出带毫秒的 ISO
 * （`new Date(ts).toISOString()` 永远是 `.000Z`），而网关存下来再返回的是不带毫秒的 `Z`。
 * 用 `JSON.stringify` 比较就永远不相等——于是"点一下但没拖动"也被当成移动提交一次 PATCH：
 * 实机表现为点选图元就写了一次库，并让 3 秒后本该消失的通知复活。
 */
export function sameAnchors(left: ReadonlyArray<ChartAssetAnchor>, right: ReadonlyArray<ChartAssetAnchor>): boolean {
  if (left.length !== right.length) return false;
  return left.every((anchor, index) => {
    const other = right[index];
    if (!other) return false;
    return sameTime(anchor.time, other.time) && samePrice(anchor.price, other.price);
  });
}

function sameTime(left: string | null, right: string | null): boolean {
  if (left === null || right === null) return left === right;
  const leftMs = Date.parse(left);
  const rightMs = Date.parse(right);
  if (Number.isNaN(leftMs) || Number.isNaN(rightMs)) return left === right;
  return leftMs === rightMs;
}

function samePrice(left: string | null, right: string | null): boolean {
  if (left === null || right === null) return left === right;
  const leftValue = Number(left);
  const rightValue = Number(right);
  if (Number.isNaN(leftValue) || Number.isNaN(rightValue)) return left === right;
  return leftValue === rightValue;
}

export function hasRequiredAnchors(kind: ChartAssetKind, anchors: ChartAssetAnchor[]) {
  // 前 N 个锚点全部有效才算完成，避免"有效但缺位"的脏序列被静默改写。
  const required = TOOL_REQUIRED_ANCHORS[kind];
  return anchors.length >= required && anchors.slice(0, required).every(isAnchorValid);
}

export function isAssetVisible(object: ChartAsset, timeframe: string, points: ReturnType<typeof normalizeChartPoints>) {
  if (object.style.hidden === true) return false;
  // "all" 之外均为"仅指定周期可见"（兼容旧值 "selected" 与更名后的 "timeframe_restricted"）。
  if (object.visibility_mode !== "all" && !object.visibility_timeframes.includes(timeframe)) return false;
  const start = object.visibility_start_at ? Date.parse(object.visibility_start_at) : Number.NEGATIVE_INFINITY;
  const end = object.visibility_end_at ? Date.parse(object.visibility_end_at) : Number.POSITIVE_INFINITY;
  if (!points.length) return true;
  return start <= points.at(-1)!.time && end >= points[0]!.time;
}

export function enqueueRealtimeBar(
  bar: KLineData,
  pendingBarsRef: MutableRefObject<KLineData[]>,
  frameRef: MutableRefObject<number | null>,
  listenersRef: MutableRefObject<Set<(bar: KLineData) => void>>,
  onApplied: (elapsedMs: number) => void,
) {
  const pending = pendingBarsRef.current;
  const last = pending.at(-1);
  if (last !== undefined && last.timestamp === bar.timestamp) {
    // 同一根的更新一拍只喂一次：后到的快照覆盖先到的（引擎的 updateData 本来就是同 ts 覆盖）。
    // 页签在后台时 rAF 不跑，没有这一步，队列会按每秒几帧无界增长。
    pending[pending.length - 1] = bar;
    return;
  }
  // 同一 rAF 窗口内收集全部新 bar，帧末按序批量应用，避免单槽覆盖丢中间 K 线。
  pending.push(bar);
  if (frameRef.current !== null) return;
  frameRef.current = window.requestAnimationFrame(() => {
    frameRef.current = null;
    const queued = pendingBarsRef.current;
    pendingBarsRef.current = [];
    if (!queued.length) return;
    const startedAt = performance.now();
    for (const next of queued) {
      listenersRef.current.forEach((listener) => listener(next));
    }
    onApplied(performance.now() - startedAt);
  });
}

export function sameTimestamps(left: KLineData[], right: KLineData[]) {
  return left.length === right.length && left.every((item, index) => item.timestamp === right[index]?.timestamp);
}

export function isRealtimeContinuation(previous: KLineData[], next: KLineData[]) {
  if (!previous.length || !next.length) return false;
  if (sameTimestamps(previous, next)) return true;
  return (
    next.length === previous.length + 1 && previous.every((item, index) => item.timestamp === next[index]?.timestamp)
  );
}
