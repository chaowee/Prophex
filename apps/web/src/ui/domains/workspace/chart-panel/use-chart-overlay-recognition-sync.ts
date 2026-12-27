import type { Chart } from "klinecharts";
import { useEffect, useRef, type MutableRefObject } from "react";

import { hasRequiredAnchors, TOOL_TO_OVERLAY, toOverlayPoints } from "./chart-panel-runtime";
import type { RecognitionPreviewOverlay } from "./chart-types";
import type { normalizeChartPoints } from "./chart-utils";
import { toReadonlyOverlayStyles } from "./drawing-style";
import { renderReadonlyPreviews } from "./readonly-previews";

/** 研究坞「识别」候选的只读虚线预览命名空间。 */
const RECOGNITION_PREVIEW_PREFIX = "recognition:";

type ChartPoints = ReturnType<typeof normalizeChartPoints>;

export function useChartOverlayRecognitionSync({
  chartRef,
  chartVersion,
  layersHidden,
  parsedDataRef,
  windowKey,
  recognitionPreviews,
  language,
}: {
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  layersHidden: boolean;
  parsedDataRef: MutableRefObject<ChartPoints>;
  windowKey: string;
  recognitionPreviews: RecognitionPreviewOverlay[];
  language: string;
}): void {
  const recognitionSignaturesRef = useRef(new Map<string, string>());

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
  }, [chartRef, chartVersion, layersHidden, parsedDataRef, recognitionPreviews, windowKey, language]);
}
