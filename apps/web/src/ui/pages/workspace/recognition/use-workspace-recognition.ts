import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ChartAssetKind, PriceScale, RecognitionCategory, RecognitionScale } from "@/generated/gateway-contracts";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type {
  ChartAsset,
  ChartAssetAnchor,
  ChartAssetDraft,
  ChartViewportFocusRequest,
  RecognitionPreviewOverlay,
} from "@/ui/domains/workspace/chart-panel";
import { useChartLayerView } from "@/ui/domains/workspace/chart-panel/chart-layers-hidden";
import { EMPTY_RECOGNITION_PREVIEWS } from "@/ui/domains/workspace/chart-panel/chart-types";

import {
  loadRecognitionScan,
  type RecognitionItemResponse,
  type RecognitionScanPayload,
} from "@/ui/domains/workspace/recognition-client";

export type RecognitionFilter = "all" | RecognitionCategory;

export interface WorkspaceRecognitionGroup {
  scale: RecognitionScale;
  setScale: (next: RecognitionScale) => void;
  categoryFilter: RecognitionFilter;
  setCategoryFilter: (next: RecognitionFilter) => void;
  previewGroup: boolean;
  togglePreviewGroup: () => void;
  loadState: "idle" | "loading" | "success" | "error";
  loadError: ErrorFact | null;
  retryScan: () => void;
  scan: RecognitionScanPayload | null;
  filteredItems: RecognitionItemResponse[];
  countsByCategory: Record<RecognitionFilter, number>;
  selectedItemId: string | null;
  hoveredItemId: string | null;
  setHoveredItemId: (itemId: string | null) => void;
  selectItem: (item: RecognitionItemResponse) => void;
  adoptItem: (item: RecognitionItemResponse) => void;
  matchedAssetIds: ReadonlyMap<string, string>;
  recognitionPreviews: RecognitionPreviewOverlay[];
  viewportFocusRequest: ChartViewportFocusRequest | null;
}

function anchorsRoughlyEqual(kind: ChartAssetKind, a: ChartAssetAnchor[], b: ChartAssetAnchor[]): boolean {
  if (a.length !== b.length || a.length === 0) return false;
  return a.every((left, index) => {
    const right = b[index];
    if (!right) return false;
    const p1 = Number(left.price);
    const p2 = Number(right.price);
    if (!Number.isFinite(p1) || !Number.isFinite(p2) || p1 <= 0 || p2 <= 0) return false;
    const relDiff = Math.abs(p1 - p2) / Math.max(p1, p2);
    if (relDiff > 1e-4) return false;
    // 水平线仅靠价格定位（允许锚点无时间字段）；其余图元同时核对锚点时刻一致
    if (kind === "horizontal_line") {
      return true;
    }
    const t1 = left.time ? Date.parse(left.time) : Number.NaN;
    const t2 = right.time ? Date.parse(right.time) : Number.NaN;
    return Number.isFinite(t1) && Number.isFinite(t2) && Math.abs(t1 - t2) < 1000;
  });
}

function findMatchingAsset(draft: ChartAssetDraft, assets: readonly ChartAsset[]): ChartAsset | undefined {
  return assets.find(
    (asset) =>
      !asset.deleted_at && asset.kind === draft.kind && anchorsRoughlyEqual(draft.kind, asset.anchors, draft.anchors),
  );
}

function toPreviewOverlay(item: RecognitionItemResponse, emphasized: boolean): RecognitionPreviewOverlay {
  return {
    item_id: item.item_id,
    kind: item.preview_draft.kind,
    anchors: item.preview_draft.anchors,
    style: item.preview_draft.style,
    note: item.preview_draft.note ?? item.title,
    emphasized,
  };
}

export function useWorkspaceRecognition({
  selectedSymbolId,
  timeframe,
  closedBarKey,
  isRecognitionActive,
  chartAssets,
  onCreateAsset,
}: {
  selectedSymbolId: string;
  timeframe: string;
  /** 最新已收盘 K 线的时间签名：盘中实时价格跳动不重扫，收线换格或切周期时自动重扫。 */
  closedBarKey: string;
  isRecognitionActive: boolean;
  chartAssets: readonly ChartAsset[];
  onCreateAsset: (draft: ChartAssetDraft) => void;
}): WorkspaceRecognitionGroup {
  const language = useUiLanguage();
  const layerView = useChartLayerView();
  const priceScale = layerView.yAxisMode === "log" ? "log" : "linear";
  const [scale, setScale] = useState<RecognitionScale>("standard");
  const [categoryFilter, setCategoryFilter] = useState<RecognitionFilter>("all");
  const [previewGroup, setPreviewGroup] = useState(false);
  const [scan, setScan] = useState<RecognitionScanPayload | null>(null);
  const [scanPriceScale, setScanPriceScale] = useState<PriceScale | null>(null);
  const [loadState, setLoadState] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [loadError, setLoadError] = useState<ErrorFact | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [hoveredItemId, setHoveredItemId] = useState<string | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const selectedItemIdRef = useRef<string | null>(null);
  selectedItemIdRef.current = selectedItemId;
  const [viewportFocusRequest, setViewportFocusRequest] = useState<ChartViewportFocusRequest | null>(null);
  const focusTokenRef = useRef(0);
  const requestGenRef = useRef(0);

  // 切币种、切周期、切尺度或切对数/线性坐标时清空单条聚焦态，避免旧选中项残留
  useEffect(() => {
    setHoveredItemId(null);
    selectedItemIdRef.current = null;
    setSelectedItemId(null);
  }, [selectedSymbolId, timeframe, scale, priceScale]);

  useEffect(() => {
    if (!isRecognitionActive || !selectedSymbolId) return;
    const generation = ++requestGenRef.current;
    const controller = new AbortController();
    setLoadState("loading");
    setLoadError(null);

    void loadRecognitionScan({ symbol: selectedSymbolId, timeframe, scale, priceScale }, { signal: controller.signal })
      .then((payload) => {
        if (!controller.signal.aborted && requestGenRef.current === generation) {
          setScan(payload);
          setScanPriceScale(priceScale);
          setLoadState("success");
          setLoadError(null);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted && requestGenRef.current === generation) {
          setLoadState("error");
          setLoadError(gatewayErrorFact(err, "图表识别"));
        }
      });

    return () => {
      controller.abort();
    };
  }, [closedBarKey, isRecognitionActive, language, priceScale, reloadToken, scale, selectedSymbolId, timeframe]);

  const activeScan = useMemo(() => {
    if (
      !scan ||
      scan.symbol.toUpperCase() !== selectedSymbolId.toUpperCase() ||
      scan.timeframe !== timeframe ||
      scan.scale !== scale ||
      scanPriceScale !== priceScale
    ) {
      return null;
    }
    return scan;
  }, [priceScale, scan, scanPriceScale, scale, selectedSymbolId, timeframe]);

  const countsByCategory = useMemo<Record<RecognitionFilter, number>>(() => {
    const counts: Record<RecognitionFilter, number> = {
      all: 0,
      trend_channel: 0,
      sr_fib: 0,
      classic_pattern: 0,
      signal_divergence: 0,
    };
    for (const item of activeScan?.items ?? []) {
      counts.all += 1;
      counts[item.category] += 1;
    }
    return counts;
  }, [activeScan]);

  const filteredItems = useMemo(() => {
    const all = activeScan?.items ?? [];
    if (categoryFilter === "all") return all;
    return all.filter((item) => item.category === categoryFilter);
  }, [activeScan, categoryFilter]);

  const matchedAssetIds = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of activeScan?.items ?? []) {
      const matched = findMatchingAsset(item.adopt_draft, chartAssets);
      if (matched) map.set(item.item_id, matched.asset_id);
    }
    return map;
  }, [activeScan, chartAssets]);

  const triggerViewportFocus = useCallback((item: RecognitionItemResponse, assetId?: string | null) => {
    const startMs = Date.parse(item.focus_start_time);
    const endMs = Date.parse(item.focus_end_time);
    focusTokenRef.current += 1;
    setViewportFocusRequest({
      token: focusTokenRef.current,
      startMs,
      endMs,
      assetId: assetId ?? null,
    });
  }, []);

  const selectItem = useCallback(
    (item: RecognitionItemResponse) => {
      const next = selectedItemIdRef.current === item.item_id ? null : item.item_id;
      selectedItemIdRef.current = next;
      setSelectedItemId(next);
      if (next !== null) triggerViewportFocus(item, null);
    },
    [triggerViewportFocus],
  );

  const adoptItem = useCallback(
    (item: RecognitionItemResponse) => {
      const existingAssetId = matchedAssetIds.get(item.item_id);
      if (existingAssetId) {
        triggerViewportFocus(item, existingAssetId);
        return;
      }
      onCreateAsset(item.adopt_draft);
      triggerViewportFocus(item, null);
    },
    [matchedAssetIds, onCreateAsset, triggerViewportFocus],
  );

  const togglePreviewGroup = useCallback(() => {
    setPreviewGroup((prev) => !prev);
  }, []);

  const retryScan = useCallback(() => {
    setReloadToken((prev) => prev + 1);
  }, []);

  const recognitionPreviews = useMemo<RecognitionPreviewOverlay[]>(() => {
    if (!isRecognitionActive || !activeScan) return EMPTY_RECOGNITION_PREVIEWS;
    const focusedId = hoveredItemId ?? selectedItemId;
    if (previewGroup) {
      if (filteredItems.length === 0) return EMPTY_RECOGNITION_PREVIEWS;
      return filteredItems.map((item) => toPreviewOverlay(item, item.item_id === focusedId));
    }
    if (!focusedId) return EMPTY_RECOGNITION_PREVIEWS;
    const target = activeScan.items.find((item) => item.item_id === focusedId);
    return target ? [toPreviewOverlay(target, true)] : EMPTY_RECOGNITION_PREVIEWS;
  }, [activeScan, filteredItems, hoveredItemId, isRecognitionActive, previewGroup, selectedItemId]);

  return {
    scale,
    setScale,
    categoryFilter,
    setCategoryFilter,
    previewGroup,
    togglePreviewGroup,
    loadState,
    loadError,
    retryScan,
    scan: activeScan,
    filteredItems,
    countsByCategory,
    selectedItemId,
    hoveredItemId,
    setHoveredItemId,
    selectItem,
    adoptItem,
    matchedAssetIds,
    recognitionPreviews,
    viewportFocusRequest,
  };
}
