import { useLayoutEffect, useRef, useState } from "react";
import type { Chart } from "klinecharts";

import { isAnchorValid, toOverlayPoint } from "./chart-panel-runtime";
import type { ChartAssetAnchor } from "./chart-types";
import { resolveAssetActionPosition } from "./object-action-position";

/**
 * 锚点（时间/价格）→ 图表区像素坐标；换不出有效像素时返回 null（浮层退到右上角）。
 * 对象工具条与候选菜单共用同一份换算，避免两处各写一遍。
 */
export function anchorToPixel(
  anchors: ChartAssetAnchor[],
  chart: Pick<Chart, "convertToPixel"> | null,
): { x: number; y: number } | null {
  const point = anchors.find(isAnchorValid);
  const source = point ? toOverlayPoint(point) : null;
  const pixel = source && chart ? (chart.convertToPixel([source]) as Array<{ x?: number; y?: number }>)[0] : undefined;
  return pixel && Number.isFinite(pixel.x) && Number.isFinite(pixel.y) ? { x: pixel.x!, y: pixel.y! } : null;
}

type Options = {
  /** 图表区局部像素坐标（由 `chart.convertToPixel` 得来）；null 时退到右上角。 */
  anchor: { x: number; y: number } | null;
  /** 需要避让的面板内其它表面（选择器）。 */
  surfaceSelector: string;
};

/**
 * 把一个绝对定位的浮层放在锚点附近，并避开面板内其它浮层。
 *
 * 对象工具条与建议操作菜单共用这一套：浮层跟着锚点走、并避让面板内其它浮层——
 * 否则点右下角的建议只会在写死的左上角（`top:54px; left:74px`）弹出来。
 */
export function useAnchoredOverlayPosition({ anchor, surfaceSelector }: Options) {
  const ref = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 0, top: 54 });

  useLayoutEffect(() => {
    const node = ref.current;
    const panel = node?.closest<HTMLElement>(".chart-panel");
    const stage = panel?.querySelector<HTMLElement>(".chart-panel__stage");
    if (!node || !panel || !stage) return;
    const update = () => {
      const panelRect = panel.getBoundingClientRect();
      const stageRect = stage.getBoundingClientRect();
      const blocked = Array.from(panel.querySelectorAll<HTMLElement>(surfaceSelector))
        .filter((candidate) => candidate !== node)
        .map((candidate) => {
          const rect = candidate.getBoundingClientRect();
          return {
            left: rect.left - panelRect.left,
            top: rect.top - panelRect.top,
            width: rect.width,
            height: rect.height,
          };
        });
      const stageOffsetLeft = Math.max(0, stageRect.left - panelRect.left);
      const stageOffsetTop = Math.max(0, stageRect.top - panelRect.top);
      setPosition(
        resolveAssetActionPosition({
          anchor: anchor ? { x: stageOffsetLeft + anchor.x, y: stageOffsetTop + anchor.y } : null,
          toolbar: { width: node.offsetWidth, height: node.offsetHeight },
          bounds: { width: panelRect.width, height: panelRect.height },
          blocked,
          insets: {
            left: stageOffsetLeft > 0 ? stageOffsetLeft + 8 : undefined,
            top: stageOffsetTop > 0 ? stageOffsetTop + 8 : undefined,
          },
        }),
      );
    };
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    observer?.observe(node);
    observer?.observe(panel);
    observer?.observe(stage);
    Array.from(panel.querySelectorAll<HTMLElement>(surfaceSelector)).forEach((other) => observer?.observe(other));
    const mutations = typeof MutationObserver === "undefined" ? null : new MutationObserver(update);
    mutations?.observe(panel, { childList: true, subtree: true });
    return () => {
      observer?.disconnect();
      mutations?.disconnect();
    };
  }, [anchor, surfaceSelector]);

  return { position, ref };
}
