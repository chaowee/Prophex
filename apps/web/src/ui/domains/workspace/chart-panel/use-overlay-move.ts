import type { Chart, Overlay } from "klinecharts";
import { useCallback, useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";

import type { MessageFact } from "@/ui/lib/gateway-client";

import { sameAnchors, toAnchors, toOverlayPoints } from "./chart-panel-runtime";
import type { ChartAsset, ChartAssetAnchor } from "./chart-types";
import { parseTimeframeMs } from "./chart-utils";

type Options = {
  onCommitMove?: (assetId: string, anchors: ChartAssetAnchor[]) => void;
  pricePrecision?: number;
  timeframe?: string;
  assets?: ChartAsset[];
  chartRef?: MutableRefObject<Chart | null>;
  setNotice?: (fact: MessageFact) => void;
};

type ActiveMove = {
  assetId: string;
  baseline: ChartAssetAnchor[];
  latest: ChartAssetAnchor[];
};

export type OverlayGestures = {
  begin: (assetId: string, overlay: Overlay) => void;
  move: (assetId: string, overlay: Overlay) => void;
  end: (assetId: string, overlay: Overlay) => void;
  pressedAssetIdRef: MutableRefObject<string | null>;
};

/** 判断图层原始多锚点在当前大周期下是否坍缩到了同一根 K 线时间桶内。 */
function hasSubBarCollapsedAnchors(anchors: ReadonlyArray<ChartAssetAnchor>, timeframe?: string): boolean {
  if (!timeframe || anchors.length < 2) return false;
  const periodMs = parseTimeframeMs(timeframe);
  if (!periodMs || periodMs <= 0) return false;
  const times = anchors.map((anchor) => (anchor.time ? Date.parse(anchor.time) : Number.NaN)).filter(Number.isFinite);
  if (times.length < 2) return false;
  for (let i = 0; i < times.length; i += 1) {
    for (let j = i + 1; j < times.length; j += 1) {
      if (times[i] !== times[j] && Math.floor(times[i]! / periodMs) === Math.floor(times[j]! / periodMs)) {
        return true;
      }
    }
  }
  return false;
}

export function useOverlayMove({ onCommitMove, pricePrecision, timeframe, assets, chartRef, setNotice }: Options) {
  const activeRef = useRef<ActiveMove | null>(null);
  const pressedAssetIdRef = useRef<string | null>(null);
  const onCommitRef = useRef(onCommitMove);
  onCommitRef.current = onCommitMove;
  const precisionRef = useRef(pricePrecision);
  precisionRef.current = pricePrecision;
  const timeframeRef = useRef(timeframe);
  timeframeRef.current = timeframe;
  const assetsRef = useRef(assets);
  assetsRef.current = assets;
  const setNoticeRef = useRef(setNotice);
  setNoticeRef.current = setNotice;
  const [gestureVersion, setGestureVersion] = useState(0);

  const finish = useCallback(
    (assetId: string, anchors: ChartAssetAnchor[]) => {
      const active = activeRef.current;
      if (!active || active.assetId !== assetId) return;
      activeRef.current = null;
      pressedAssetIdRef.current = null;
      setGestureVersion((version) => version + 1);
      if (sameAnchors(anchors, active.baseline)) return;
      const persisted = assetsRef.current?.find((item) => item.asset_id === assetId);
      if (persisted && hasSubBarCollapsedAnchors(persisted.anchors, timeframeRef.current)) {
        chartRef?.current?.overrideOverlay({ id: assetId, points: toOverlayPoints(persisted.anchors) });
        setNoticeRef.current?.({
          kind: "key",
          zh: "该图层绘于更细周期，当前大周期合并在同一根 K 线内，请切回细周期拖动锚点。",
        });
        return;
      }
      onCommitRef.current?.(assetId, anchors);
    },
    [chartRef],
  );

  const begin = useCallback(
    (assetId: string, overlay: Overlay) => {
      const previous = activeRef.current;
      if (previous) finish(previous.assetId, previous.latest);
      const anchors = toAnchors(overlay.points, precisionRef.current);
      activeRef.current = { assetId, baseline: anchors, latest: anchors };
      pressedAssetIdRef.current = assetId;
    },
    [finish],
  );

  const move = useCallback((assetId: string, overlay: Overlay) => {
    const active = activeRef.current;
    if (!active || active.assetId !== assetId) return;
    active.latest = toAnchors(overlay.points, precisionRef.current);
  }, []);

  const end = useCallback(
    (assetId: string, overlay: Overlay) => {
      finish(assetId, toAnchors(overlay.points, precisionRef.current));
    },
    [finish],
  );

  useEffect(() => {
    const flushSoon = () => {
      window.setTimeout(() => {
        const active = activeRef.current;
        if (active) finish(active.assetId, active.latest);
      }, 0);
    };
    const flushNow = () => {
      const active = activeRef.current;
      if (active) finish(active.assetId, active.latest);
    };
    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") flushNow();
    };
    window.addEventListener("pointerup", flushSoon);
    window.addEventListener("pointercancel", flushSoon);
    window.addEventListener("blur", flushSoon);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.removeEventListener("pointerup", flushSoon);
      window.removeEventListener("pointercancel", flushSoon);
      window.removeEventListener("blur", flushSoon);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      flushNow();
    };
  }, [finish]);

  const gestures = useMemo<OverlayGestures>(() => ({ begin, move, end, pressedAssetIdRef }), [begin, end, move]);

  return { gestures, gestureVersion };
}
