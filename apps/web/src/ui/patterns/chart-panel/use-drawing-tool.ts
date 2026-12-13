import type { Chart, OverlayEvent, OverlayMode } from "klinecharts";
import { useCallback, useEffect, useRef, useState, type MutableRefObject } from "react";

import { tWarn } from "@/ui/lib/i18n/ui-language";

import { writeLayersHidden, type ChartMagnetMode, type ChartToolDrawerId } from "./chart-layers-hidden";
import { TOOL_REQUIRED_ANCHORS, TOOL_TO_OVERLAY, hasRequiredAnchors, toAnchors } from "./chart-panel-runtime";
import type { ChartTool } from "./chart-panel-view-types";
import { TOOL_RAIL } from "./chart-tool-rail";
import type {
  AnnotationDiscardRequest,
  ChartAssetDraft,
  ChartPanelProps,
  ChartToolPreference,
  PendingAnnotation,
} from "./chart-types";
import { toKlineOverlayStyles } from "./drawing-style";
import type { SelectionBoxState } from "./use-box-selection";

type Options = {
  chartRef: MutableRefObject<Chart | null>;
  symbol?: string;
  layersHidden?: boolean;
  magnetMode?: ChartMagnetMode;
  lockDrawing?: boolean;
  pricePrecision?: number;
  onRememberDrawerTool?: (drawerId: ChartToolDrawerId, tool: ChartTool) => void;
  preferences: ChartToolPreference[];
  pendingAnnotation: PendingAnnotation | null;
  annotationTriggerRef: MutableRefObject<HTMLElement | null>;
  onCreateAsset?: ChartPanelProps["onCreateAsset"];
  onSavePreference?: ChartPanelProps["onSavePreference"];
  setSelectionMode: (value: boolean) => void;
  setSelectionBox: (value: SelectionBoxState | null) => void;
  setLockedSkipMessage: (message: string | null) => void;
  setPendingAnnotation: (value: PendingAnnotation | null) => void;
  setAnnotationDiscardRequest: (value: AnnotationDiscardRequest | null) => void;
};

type OverlayDrawEvent = OverlayEvent<unknown>;

type OverlayHandlers = {
  onCancel: () => void;
  onDrawCleanup: (rearm: boolean) => void;
  onDrawingStep: (step: number) => void;
  onLockedSkip: (message: string) => void;
  onPendingAnnotation: (draft: ChartAssetDraft, position: { x: number; y: number }) => void;
  onPersistDraft: (draft: ChartAssetDraft) => void;
};

function drawerIdForTool(tool: ChartTool): ChartToolDrawerId | null {
  for (const { entry } of TOOL_RAIL) {
    if (entry.type === "drawer" && entry.tools.includes(tool)) {
      return entry.id;
    }
  }
  return null;
}

function buildOverlayHandlers(
  context: {
    mode: OverlayMode;
    pricePrecision?: number;
    style: Record<string, unknown>;
    tool: ChartTool;
  },
  handlers: OverlayHandlers,
) {
  const { mode, pricePrecision, style, tool } = context;
  let endedNormally = false;
  return {
    name: TOOL_TO_OVERLAY[tool],
    mode,
    styles: toKlineOverlayStyles(style),
    onDrawStart: () => handlers.onDrawingStep(1),
    onDrawing: ({ overlay }: { overlay: { currentStep: number } }) =>
      handlers.onDrawingStep(Math.min(overlay.currentStep, TOOL_REQUIRED_ANCHORS[tool])),
    onRightClick: (event: OverlayDrawEvent) => {
      event.preventDefault?.();
      endedNormally = true;
      handlers.onCancel();
      return true;
    },
    onRemoved: () => {
      if (!endedNormally) {
        handlers.onDrawCleanup(false);
      }
    },
    onDrawEnd: (event: OverlayDrawEvent) => {
      endedNormally = true;
      const anchors = toAnchors(event.overlay.points, pricePrecision);
      event.chart.removeOverlay({ id: event.overlay.id });
      if (!hasRequiredAnchors(tool, anchors)) {
        handlers.onDrawCleanup(false);
        handlers.onLockedSkip(tWarn("绘制尚未完成，未保存图层。请重新绘制。"));
        return;
      }
      const draft: ChartAssetDraft = {
        kind: tool,
        anchors,
        style,
        visibility_mode: "all",
        visibility_timeframes: [],
      };
      if (tool === "text" || tool === "marker") {
        handlers.onDrawCleanup(false);
        const point = event.overlay.points.at(-1);
        const converted = point ? event.chart.convertToPixel([point]) : null;
        const pixel = Array.isArray(converted) ? converted[0] : converted;
        handlers.onPendingAnnotation(draft, {
          x: pixel?.x ?? 8,
          y: pixel?.y ?? 8,
        });
        return;
      }
      handlers.onPersistDraft(draft);
      handlers.onDrawCleanup(true);
    },
  };
}

export function useDrawingTool({
  chartRef,
  symbol,
  layersHidden,
  magnetMode = "normal",
  lockDrawing = false,
  pricePrecision,
  onRememberDrawerTool,
  preferences,
  pendingAnnotation,
  annotationTriggerRef,
  onCreateAsset,
  onSavePreference,
  setSelectionMode,
  setSelectionBox,
  setLockedSkipMessage,
  setPendingAnnotation,
  setAnnotationDiscardRequest,
}: Options) {
  const [activeTool, setActiveTool] = useState<ChartTool | null>(null);
  const [drawingStep, setDrawingStep] = useState(1);
  const activeDrawingOverlayIdRef = useRef<string | null>(null);
  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;
  const prevSymbolRef = useRef(symbol);
  const onCreateAssetRef = useRef(onCreateAsset);
  onCreateAssetRef.current = onCreateAsset;
  const onSavePreferenceRef = useRef(onSavePreference);
  onSavePreferenceRef.current = onSavePreference;
  const magnetModeRef = useRef(magnetMode);
  magnetModeRef.current = magnetMode;
  const modifierInvertedRef = useRef(false);
  const lockDrawingRef = useRef(lockDrawing);
  lockDrawingRef.current = lockDrawing;
  const pricePrecisionRef = useRef(pricePrecision);
  pricePrecisionRef.current = pricePrecision;
  const preferencesRef = useRef(preferences);
  preferencesRef.current = preferences;
  const spawnToolOverlayRef = useRef<(tool: ChartTool) => boolean>(() => false);

  const effectiveOverlayMode = useCallback((): OverlayMode => {
    const base = magnetModeRef.current;
    if (!modifierInvertedRef.current) return base;
    return base === "weak_magnet" ? "normal" : "weak_magnet";
  }, []);

  // 绘制期间支持切换磁吸开关或按住 Ctrl / Meta 键实时反向切换 OHLC 吸附状态。
  useEffect(() => {
    const syncActiveOverlayMode = () => {
      const id = activeDrawingOverlayIdRef.current;
      const chart = chartRef.current;
      if (!id || !chart || typeof chart.overrideOverlay !== "function") return;
      chart.overrideOverlay({ id, mode: effectiveOverlayMode() });
    };
    syncActiveOverlayMode();
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.key === "Control" || event.key === "Meta") && !modifierInvertedRef.current) {
        modifierInvertedRef.current = true;
        syncActiveOverlayMode();
      }
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if ((event.key === "Control" || event.key === "Meta") && modifierInvertedRef.current) {
        modifierInvertedRef.current = false;
        syncActiveOverlayMode();
      }
    };
    const onBlur = () => {
      if (modifierInvertedRef.current) {
        modifierInvertedRef.current = false;
        syncActiveOverlayMode();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
    };
  }, [chartRef, effectiveOverlayMode, magnetMode]);

  const cancelActiveDrawing = useCallback(() => {
    const id = activeDrawingOverlayIdRef.current;
    activeDrawingOverlayIdRef.current = null;
    if (id) chartRef.current?.removeOverlay({ id });
    setActiveTool(null);
    setDrawingStep(1);
  }, [chartRef]);

  const persistDraft = useCallback((draft: ChartAssetDraft) => {
    onCreateAssetRef.current?.(draft);
    onSavePreferenceRef.current?.(draft.kind, draft.style);
  }, []);

  // 切换交易对时撤销进行中的绘制与未提交批注，防止画布回调把新标的点位写进旧标的数据库。
  useEffect(() => {
    if (prevSymbolRef.current === symbol) return;
    prevSymbolRef.current = symbol;
    cancelActiveDrawing();
    setPendingAnnotation(null);
    setAnnotationDiscardRequest(null);
  }, [cancelActiveDrawing, setAnnotationDiscardRequest, setPendingAnnotation, symbol]);

  const spawnToolOverlay = useCallback(
    (tool: ChartTool): boolean => {
      const chart = chartRef.current;
      if (!chart) return false;
      const spawnSymbol = symbolRef.current;
      const style = preferencesRef.current.find((item) => item.tool === tool)?.style ?? {};
      const overlayId = chart.createOverlay(
        buildOverlayHandlers(
          {
            mode: effectiveOverlayMode(),
            pricePrecision: pricePrecisionRef.current,
            style,
            tool,
          },
          {
            onCancel: cancelActiveDrawing,
            onDrawCleanup: (allowRearm) => {
              activeDrawingOverlayIdRef.current = null;
              if (allowRearm && lockDrawingRef.current && symbolRef.current === spawnSymbol) {
                queueMicrotask(() => {
                  if (!lockDrawingRef.current || symbolRef.current !== spawnSymbol) return;
                  spawnToolOverlayRef.current(tool);
                });
                return;
              }
              setActiveTool(null);
              setDrawingStep(1);
            },
            onDrawingStep: setDrawingStep,
            onLockedSkip: setLockedSkipMessage,
            onPendingAnnotation: (draft, position) => {
              if (symbolRef.current !== spawnSymbol) return;
              setPendingAnnotation({ tool: tool as "text" | "marker", draft, position });
            },
            onPersistDraft: (draft) => {
              if (symbolRef.current !== spawnSymbol) return;
              persistDraft(draft);
            },
          },
        ),
      );
      if (typeof overlayId !== "string") {
        setLockedSkipMessage(tWarn("这个绘图工具没能启动（画布还没有准备好）。再点一次试试。"));
        setActiveTool(null);
        return false;
      }
      setActiveTool(tool);
      setDrawingStep(1);
      activeDrawingOverlayIdRef.current = overlayId;
      return true;
    },
    [cancelActiveDrawing, chartRef, effectiveOverlayMode, persistDraft, setLockedSkipMessage, setPendingAnnotation],
  );
  spawnToolOverlayRef.current = spawnToolOverlay;

  const activateTool = useCallback(
    (tool: ChartTool, discardPending: boolean) => {
      if (pendingAnnotation && !discardPending) {
        setAnnotationDiscardRequest({ tool });
        return;
      }
      annotationTriggerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      setSelectionMode(false);
      setSelectionBox(null);
      if (activeTool === tool) {
        cancelActiveDrawing();
        return;
      }
      if (layersHidden) {
        writeLayersHidden(false);
      }
      const drawerId = drawerIdForTool(tool);
      if (drawerId) {
        onRememberDrawerTool?.(drawerId, tool);
      }
      cancelActiveDrawing();
      setPendingAnnotation(null);
      spawnToolOverlay(tool);
    },
    [
      activeTool,
      annotationTriggerRef,
      cancelActiveDrawing,
      layersHidden,
      onRememberDrawerTool,
      pendingAnnotation,
      setAnnotationDiscardRequest,
      setPendingAnnotation,
      setSelectionBox,
      setSelectionMode,
      spawnToolOverlay,
    ],
  );

  const createAsset = useCallback((tool: ChartTool) => activateTool(tool, false), [activateTool]);

  const confirmDiscardAnnotation = useCallback(
    (tool: ChartTool | null) => {
      setAnnotationDiscardRequest(null);
      setPendingAnnotation(null);
      if (tool) activateTool(tool, true);
      else annotationTriggerRef.current?.focus();
    },
    [activateTool, annotationTriggerRef, setAnnotationDiscardRequest, setPendingAnnotation],
  );

  return {
    activeTool,
    drawingStep,
    activeDrawingOverlayIdRef,
    activateTool,
    createAsset,
    confirmDiscardAnnotation,
    cancelActiveDrawing,
    persistDraft,
  };
}
