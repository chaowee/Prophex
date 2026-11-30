import type { Chart, OverlayMode } from "klinecharts";
import { useEffect, useRef, type MutableRefObject } from "react";

import { translate, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { chartSuggestionLabel } from "./chart-labels";
import {
  hasRequiredAnchors,
  isAssetVisible,
  overlayNameForSuggestion,
  overlayValue,
  TOOL_TO_OVERLAY,
  toOverlayPoints,
} from "./chart-panel-runtime";
import { toReadonlyOverlayStyles, toSuggestionOverlayStyles } from "./drawing-style";
import { PLAN_BOX_OVERLAY_NAME, planBoxPoints, planBoxPreviews } from "./chart-plan-box";
import { withSuggestionColour } from "./chart-suggestion-colours";
import { suggestionKeyOf, suggestionSideKeyOf } from "./chart-suggestion-key";
import { renderReadonlyPreviews } from "./readonly-previews";
import { renderLevelMarks } from "./chart-level-marks";
import type { MarketLevel, RecognitionPreviewOverlay } from "./chart-types";
import { EMPTY_RECOGNITION_PREVIEWS, EMPTY_SUGGESTIONS } from "./chart-types";
import type { ChartAsset, PlanBoxSuppression, ReportChartSuggestion } from "./chart-types";
import type { normalizeChartPoints } from "./chart-utils";
import type { OverlayGestures } from "./use-overlay-move";

/** 报告建议预览的覆盖层命名空间。 */
const SUGGESTION_PREVIEW_PREFIX = "suggestion:";
/** 方案框预览的命名空间：它由三条建议合成，所以自起一套（清理时不会扫掉那三条的横线）。 */
const PLAN_BOX_PREVIEW_PREFIX = "plan-box:";
/** 研究坞「识别」候选的只读虚线预览命名空间。 */
const RECOGNITION_PREVIEW_PREFIX = "recognition:";
/** 方案框只替代这三条横线；观察区与条件不是横线，继续画。 */
const PLAN_TRIO_KINDS: ReadonlySet<ReportChartSuggestion["kind"]> = new Set(["entry", "invalidation", "target"]);

type ChartPoints = ReturnType<typeof normalizeChartPoints>;

type Options = {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  /** 拖动/缩放的手势入口：手势期间这里只读 `pressedAssetIdRef`，不写模型。 */
  gestures: OverlayGestures;
  /** 手势结束的递增令牌：让 effect 在"拖动期间模型被改过"时补一次同步。 */
  gestureVersion: number;
  /** 「隐藏图层」偏好：隐藏时全部图层与未保留的两套预览一起收（"清场"的唯一语义）。 */
  layersHidden: boolean;
  magnetMode?: OverlayMode;
  assets: ChartAsset[];
  overlaySignaturesRef: MutableRefObject<Map<string, string>>;
  parsedData: ChartPoints;
  updateSelection: (next: Set<string>) => void;
  /** 右键落在一条图层上（已在 `overlayValue` 里 preventDefault，库不会删它）：交给应用开对象菜单。 */
  onAssetContextMenu: (object: ChartAsset, anchor: { x: number; y: number }) => void;
  /** 用户刚碰过某条图层（点中/拖动结束）。调用方拿它区分"点图层"与"点空白画布"。 */
  onOverlayInteract: () => void;
  suggestions: ReportChartSuggestion[];
  /** 选中方案的框：非空时优先；它只参与框，不进建议列表。 */
  planBoxSuggestions?: ReportChartSuggestion[];
  /** 该报告+方向不合成框：条件单未确认成交时，三档建议只按单线画。 */
  planBoxSuppression?: PlanBoxSuppression | null;
  /** 研究坞「识别」面板的只读虚线预览。 */
  recognitionPreviews?: RecognitionPreviewOverlay[];
  /** E 位族的只读叠加：开关关掉时为空数组，renderLevelMarks 自会清场。 */
  marketLevels?: MarketLevel[];
  timeframe: string;
};

/** Synchronizes persisted assets and read-only report projections without moving the viewport. */
export function useChartOverlaySync({
  chartRef,
  chartVersion,
  gestures,
  gestureVersion,
  layersHidden,
  magnetMode,
  assets,
  overlaySignaturesRef,
  parsedData,
  updateSelection,
  onAssetContextMenu,
  onOverlayInteract,
  suggestions,
  planBoxSuggestions = EMPTY_SUGGESTIONS,
  planBoxSuppression = null,
  recognitionPreviews = EMPTY_RECOGNITION_PREVIEWS,
  marketLevels,
  timeframe,
}: Options) {
  const language = useUiLanguage();
  // 实时那一根的收盘价/成交量每帧都会变，但 overlay 的锚点是时间戳：只要窗口的
  // 首/末根时间与根数没变，这一屏对 overlay 就没有新事实。用这个键当 effect 依赖，
  // 避免每根 tick 都把全部图层与预览重算一遍（签名表只挡"重复写"，挡不住这次重算）。
  const parsedDataRef = useRef(parsedData);
  parsedDataRef.current = parsedData;
  const windowKey =
    parsedData.length === 0
      ? "empty"
      : `${parsedData[0]!.ts}:${parsedData[parsedData.length - 1]!.ts}:${parsedData.length}`;

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const data = parsedDataRef.current;

    // 没有 K 线时不渲染任何图层：锚点换不成坐标，图形（尤其是备注文字）会被丢到边上，
    // 加载期间就会看到一条悬空的报告文本。置空后下面既有的移除循环会自动清干净。
    // 「隐藏图层」也在这里收口：一键清场时全部图层一起收。
    const renderable =
      data.length > 0 && !layersHidden
        ? assets.filter((item) => isAssetVisible(item, timeframe, data) && hasRequiredAnchors(item.kind, item.anchors))
        : [];
    const nextIds = new Set(renderable.map((item) => item.asset_id));
    for (const id of overlaySignaturesRef.current.keys()) {
      if (!nextIds.has(id)) {
        chart.removeOverlay({ id });
        overlaySignaturesRef.current.delete(id);
      }
    }

    for (const object of renderable) {
      // 手势进行中的那一条：几何由 klinecharts 自己持有，模型里的锚点可能还是上一次落库的。
      // 这时 override 会把用户手上的线拽回去，并换掉回调闭包；拖动结束后 `gestureVersion`
      // 会再跑一次本 effect，把拖动期间到达的模型变化补上。
      if (gestures.pressedAssetIdRef.current === object.asset_id) continue;
      const signature = JSON.stringify([
        object.kind,
        object.anchors,
        object.style,
        object.note,
        magnetMode ?? "normal",
      ]);
      if (overlaySignaturesRef.current.get(object.asset_id) === signature) continue;

      const value = overlayValue(
        object,
        {
          onSelect: () => updateSelection(new Set([object.asset_id])),
          onPressStart: (overlay) => gestures.begin(object.asset_id, overlay),
          onMoving: (overlay) => gestures.move(object.asset_id, overlay),
          onMoveEnd: (overlay) => gestures.end(object.asset_id, overlay),
          onContextMenu: (anchor) => onAssetContextMenu(object, anchor),
          onInteract: onOverlayInteract,
        },
        magnetMode,
      );
      if (chart.getOverlays({ id: object.asset_id }).length) chart.overrideOverlay(value);
      else chart.createOverlay(value);
      overlaySignaturesRef.current.set(object.asset_id, signature);
    }
  }, [
    chartRef,
    chartVersion,
    gestures,
    gestureVersion,
    assets,
    overlaySignaturesRef,
    windowKey,
    updateSelection,
    onAssetContextMenu,
    onOverlayInteract,
    timeframe,
    layersHidden,
    magnetMode,
  ]);

  // 预览层的内容签名表，与对象半区同一套幂等思路。预览这段 effect 依赖的是**窗口键**
  //（首/末根时间 + 根数），不是每根实时 K 线的价格；同一窗口内只有回调内容变化才会重跑，
  // 没有签名时每次都要把全部预览重新 overrideOverlay（klinecharts 会为它重建/重算图层），
  // 成本与建议数 × 推送频率成正比，而绝大多数推送并没有改变任何一条预览的内容。
  const previewSignaturesRef = useRef(new Map<string, string>());
  const planBoxSignaturesRef = useRef(new Map<string, string>());
  const recognitionSignaturesRef = useRef(new Map<string, string>());
  const levelSignaturesRef = useRef(new Map<string, string>());

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const data = parsedDataRef.current;

    // 「隐藏图层」时未保留的建议预览一起收：与图层同一句话——现在不想看图上的杂物。
    // 没有 K 线时同样不渲染（同上）。
    const visible = data.length > 0 && !layersHidden ? suggestions.filter(isSuggestionPreviewVisible) : [];
    const activePlanBoxSuggestions =
      data.length > 0 && !layersHidden
        ? planBoxSuggestions.filter(
            (item) =>
              isSuggestionPreviewVisible(item) &&
              (!planBoxSuppression ||
                item.report_id !== planBoxSuppression.reportId ||
                item.side !== planBoxSuppression.side),
          )
        : [];
    // 统计哪些 (report_id, side) 拥有合法的选中方案（入场 + 失效齐备）。
    // 当切到更细周期（如 15m 的 400 根窗口晚于 report.updated_at）导致 `planBoxPreviews`
    // 无法定位锚点根而不画方案框时，仍须压制同侧的原始模型建议，并把选中方案自身的三条价位
    // 退化为只读水平线预览，保证各周期看到的始终是同一组选定方案价位。
    const planKindsBySide = new Map<string, Set<ReportChartSuggestion["kind"]>>();
    for (const item of activePlanBoxSuggestions) {
      if (item.side !== "long" && item.side !== "short") continue;
      const sideKey = suggestionSideKeyOf(item);
      const kinds = planKindsBySide.get(sideKey) ?? new Set<ReportChartSuggestion["kind"]>();
      kinds.add(item.kind);
      planKindsBySide.set(sideKey, kinds);
    }
    const validSelectedPlanSides = new Set<string>();
    for (const [sideKey, kinds] of planKindsBySide) {
      if (kinds.has("entry") && kinds.has("invalidation")) {
        validSelectedPlanSides.add(sideKey);
      }
    }
    // 三条齐全的报告合成一个方案框（`chart-plan-box`），那三条**不再各画一条横线**：
    // 框与线同时出现等于同一件事在图上说了两遍，而框的位置与线并不重合（框向右投射）。
    // 选中方案优先：把它放在最前面，同一个 report+side 桶里 `firstPriced`
    // 先取到它；其它方向仍由模型建议成框。
    const boxSources =
      data.length > 0 && !layersHidden
        ? activePlanBoxSuggestions.length > 0
          ? [...activePlanBoxSuggestions, ...visible]
          : visible
        : [];
    const { previews: synthesizedPlanBoxes } = planBoxPreviews(boxSources, data);
    // 条件单未确认成交的那一侧不合成框：即使模型建议凑齐了入场/失效/目标，也按三条
    // 单线画。只丢这一侧，其他方向的方案框照旧。
    const planBoxes = planBoxSuppression
      ? synthesizedPlanBoxes.filter(
          (box) => box.reportId !== planBoxSuppression.reportId || box.side !== planBoxSuppression.side,
        )
      : synthesizedPlanBoxes;
    // 被丢掉的框不能消费它的三条键，否则单线也被一起藏掉。
    const consumedKeys = new Set(
      planBoxes.flatMap((box) =>
        box.suggestionKeys.map((key) => suggestionKeyOf({ report_id: box.reportId, suggestion_key: key })),
      ),
    );
    const selectedPlanBoxKeys = new Set(activePlanBoxSuggestions.map((item) => item.suggestion_key));
    const renderedSelectedBoxSides = new Set(
      planBoxes
        .filter((box) => {
          const entryKey = box.suggestionKeys[0];
          return entryKey !== undefined && selectedPlanBoxKeys.has(entryKey);
        })
        .map((box) => suggestionSideKeyOf({ report_id: box.reportId, side: box.side })),
    );
    const planBoxSides = new Set([...renderedSelectedBoxSides, ...validSelectedPlanSides]);
    const fallbackPlanLines = activePlanBoxSuggestions.filter((item) => {
      const sideKey = suggestionSideKeyOf(item);
      return validSelectedPlanSides.has(sideKey) && !renderedSelectedBoxSides.has(sideKey);
    });
    const previews = [
      ...fallbackPlanLines,
      ...visible.filter(
        (item) =>
          !consumedKeys.has(suggestionKeyOf(item)) &&
          !(planBoxSides.has(suggestionSideKeyOf(item)) && PLAN_TRIO_KINDS.has(item.kind)),
      ),
    ];
    renderReadonlyPreviews(chart, previews, {
      prefix: SUGGESTION_PREVIEW_PREFIX,
      keyOf: (item) => suggestionKeyOf(item),
      nameOf: (item) => overlayNameForSuggestion(item),
      pointsOf: (item) => toOverlayPoints(item.anchors),
      // 建议**与自绘同形**：区分由来源标签与处理状态承担，不再靠线型；
      // **颜色按类别从令牌取**。
      stylesOf: (item) => toSuggestionOverlayStyles(withSuggestionColour(item.style, item.kind)),
      noteOf: (item) => item.note ?? chartSuggestionLabel(item.kind),
      signatureOf: (item) =>
        JSON.stringify([language, item.object_kind, item.anchors, item.style, item.note, item.kind]),
      signatures: previewSignaturesRef.current,
    });
    renderReadonlyPreviews(chart, planBoxes, {
      prefix: PLAN_BOX_PREVIEW_PREFIX,
      keyOf: (item) => `${item.reportId}:${item.side}`,
      nameOf: () => PLAN_BOX_OVERLAY_NAME,
      pointsOf: (item) => planBoxPoints(item),
      stylesOf: (item) => toSuggestionOverlayStyles(withSuggestionColour(item.enterStyle, "entry")),
      noteOf: (item) =>
        translate("报告{side}方案框（向右投射）：入场 {entry} · 失效 {invalidation} · 目标 {target}", language, {
          side: translate(item.side === "long" ? "多头" : "空头", language),
          entry: formatPlanBoxNotePrice(item.entry),
          invalidation: formatPlanBoxNotePrice(item.invalidation),
          target: formatPlanBoxNotePrice(item.target),
        }),
      signatureOf: (item) => JSON.stringify([language, item.entry, item.invalidation, item.target, item.leftIndex]),
      signatures: planBoxSignaturesRef.current,
    });
  }, [chartRef, chartVersion, layersHidden, windowKey, suggestions, planBoxSuggestions, planBoxSuppression, language]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const data = parsedDataRef.current;
    if (data.length === 0 || layersHidden) {
      renderLevelMarks(chart, [], null, levelSignaturesRef.current, language);
      return;
    }
    renderLevelMarks(
      chart,
      marketLevels ?? [],
      data[data.length - 1]?.ts ?? null,
      levelSignaturesRef.current,
      language,
    );
  }, [chartRef, chartVersion, layersHidden, marketLevels, windowKey, language]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const data = parsedDataRef.current;
    const visibleItems =
      data.length > 0 && !layersHidden
        ? recognitionPreviews.filter((item) => hasRequiredAnchors(item.kind, item.anchors))
        : [];
    renderReadonlyPreviews(chart, visibleItems, {
      prefix: RECOGNITION_PREVIEW_PREFIX,
      keyOf: (item) => item.item_id,
      nameOf: (item) => TOOL_TO_OVERLAY[item.kind],
      pointsOf: (item) => toOverlayPoints(item.anchors),
      stylesOf: (item) =>
        toReadonlyOverlayStyles({
          ...item.style,
          opacity: item.emphasized === false ? 0.72 : 1,
          size: item.emphasized ? 2 : 1.5,
          dash: item.emphasized ? [6, 4] : [5, 5],
        }),
      noteOf: (item) => item.note ?? "",
      signatureOf: (item) =>
        JSON.stringify([language, item.kind, item.anchors, item.style, item.note, item.emphasized]),
      signatures: recognitionSignaturesRef.current,
    });
  }, [chartRef, chartVersion, layersHidden, recognitionPreviews, windowKey, language]);
}

/** 建议预览只在 pending 时可见；ignored 是用户已经划掉的那一组。 */
export function isSuggestionPreviewVisible(suggestion: ReportChartSuggestion) {
  return suggestion.status === "pending";
}

function formatPlanBoxNotePrice(raw: string): string {
  const num = Number(raw);
  if (!Number.isFinite(num)) return raw;
  const abs = Math.abs(num);
  if (abs >= 1) {
    return num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  return raw;
}
