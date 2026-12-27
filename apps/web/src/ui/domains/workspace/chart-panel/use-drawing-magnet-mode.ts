import type { Chart, OverlayMode } from "klinecharts";
import { useCallback, useEffect, useRef, type MutableRefObject } from "react";

import type { ChartMagnetMode } from "./chart-layers-hidden";

export function useDrawingMagnetMode({
  chartRef,
  magnetMode,
  activeDrawingOverlayIdRef,
}: {
  chartRef: MutableRefObject<Chart | null>;
  magnetMode: ChartMagnetMode;
  activeDrawingOverlayIdRef: MutableRefObject<string | null>;
}): () => OverlayMode {
  const magnetModeRef = useRef(magnetMode);
  magnetModeRef.current = magnetMode;
  const modifierInvertedRef = useRef(false);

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
  }, [activeDrawingOverlayIdRef, chartRef, effectiveOverlayMode, magnetMode]);

  return effectiveOverlayMode;
}
