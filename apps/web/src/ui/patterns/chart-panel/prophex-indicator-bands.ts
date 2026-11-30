import type { IndicatorDrawCallback, IndicatorFigure, IndicatorFigureStyle } from "klinecharts";

import { rawDesignTokens } from "@/ui/tokens/raw";

/**
 * 图表指标色带、云层、阈值参考轴与主次线型画布工具。
 *
 * 所有颜色均取自 `rawDesignTokens.color.chart`，零硬编码色值；
 * `draw` 回调统一返回 `false`，先铺底层半透明色带/参考轴，再由引擎在顶层绘制清晰线条与最新值标牌。
 */
export const chartPalette = rawDesignTokens.color.chart;

export function solidLineStyle(color: string, size = 1.35): () => IndicatorFigureStyle {
  return () => ({
    color,
    size,
  });
}

export function dashedLineStyle(
  color: string,
  size = 1.15,
  dash: [number, number] = [4, 3],
): () => IndicatorFigureStyle {
  return () => ({
    style: "dashed" as unknown as undefined,
    dashedValue: dash,
    color,
    size,
  });
}

export function buildChannelFigures<D extends { up?: number; mid?: number; dn?: number }>(
  titles: { up: string; mid: string; dn: string },
  colors: { edge: string; mid: string },
  options?: { midDashed?: boolean },
): Array<IndicatorFigure<D>> {
  return [
    { key: "up", title: titles.up, type: "line", styles: solidLineStyle(colors.edge, 1.05) },
    {
      key: "mid",
      title: titles.mid,
      type: "line",
      styles: options?.midDashed ? dashedLineStyle(colors.mid, 1.25) : solidLineStyle(colors.mid, 1.5),
    },
    { key: "dn", title: titles.dn, type: "line", styles: solidLineStyle(colors.edge, 1.05) },
  ];
}

function visibleBounds(
  chart: { getVisibleRange: () => { from: number; to: number } },
  total: number,
): [number, number] {
  if (total <= 0) return [0, -1];
  const range = chart.getVisibleRange();
  const from = Math.max(0, (Number.isFinite(range.from) ? range.from : 0) - 1);
  const to = Math.min(total - 1, (Number.isFinite(range.to) ? range.to : total - 1) + 1);
  return [from, to];
}

export function createChannelBandDraw<D = unknown>(
  upperKey: string,
  lowerKey: string,
  fillColor: string,
): IndicatorDrawCallback<D, number, unknown> {
  return ({ ctx, chart, indicator, xAxis, yAxis }) => {
    const result = indicator.result as ReadonlyArray<Record<string, number | undefined>>;
    const [from, to] = visibleBounds(chart, result.length);
    if (to - from < 1) return false;

    let segment: Array<{ x: number; yu: number; yl: number }> = [];
    const flush = () => {
      if (segment.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(segment[0]!.x, segment[0]!.yu);
        for (let idx = 1; idx < segment.length; idx += 1) {
          ctx.lineTo(segment[idx]!.x, segment[idx]!.yu);
        }
        for (let idx = segment.length - 1; idx >= 0; idx -= 1) {
          ctx.lineTo(segment[idx]!.x, segment[idx]!.yl);
        }
        ctx.closePath();
        ctx.fillStyle = fillColor;
        ctx.fill();
      }
      segment = [];
    };

    for (let i = from; i <= to; i += 1) {
      const row = result[i];
      const uVal = row?.[upperKey];
      const lVal = row?.[lowerKey];
      if (uVal === undefined || lVal === undefined || !Number.isFinite(uVal) || !Number.isFinite(lVal)) {
        flush();
        continue;
      }
      segment.push({
        x: xAxis.convertToPixel(i),
        yu: yAxis.convertToPixel(uVal),
        yl: yAxis.convertToPixel(lVal),
      });
    }
    flush();
    return false;
  };
}

export function createDualRegimeCloudDraw<D = unknown>(
  keyA: string,
  keyB: string,
  bullFill: string,
  bearFill: string,
): IndicatorDrawCallback<D, number, unknown> {
  return ({ ctx, chart, indicator, xAxis, yAxis }) => {
    const result = indicator.result as ReadonlyArray<Record<string, number | undefined>>;
    const [from, to] = visibleBounds(chart, result.length);
    for (let i = Math.max(1, from); i <= to; i += 1) {
      const prev = result[i - 1];
      const curr = result[i];
      const a0 = prev?.[keyA];
      const b0 = prev?.[keyB];
      const a1 = curr?.[keyA];
      const b1 = curr?.[keyB];
      if (
        a0 === undefined ||
        b0 === undefined ||
        a1 === undefined ||
        b1 === undefined ||
        !Number.isFinite(a0) ||
        !Number.isFinite(b0) ||
        !Number.isFinite(a1) ||
        !Number.isFinite(b1)
      ) {
        continue;
      }
      const x0 = xAxis.convertToPixel(i - 1);
      const x1 = xAxis.convertToPixel(i);
      const ya0 = yAxis.convertToPixel(a0);
      const yb0 = yAxis.convertToPixel(b0);
      const ya1 = yAxis.convertToPixel(a1);
      const yb1 = yAxis.convertToPixel(b1);
      const d0 = a0 - b0;
      const d1 = a1 - b1;

      if (d0 * d1 >= 0) {
        ctx.beginPath();
        ctx.moveTo(x0, ya0);
        ctx.lineTo(x1, ya1);
        ctx.lineTo(x1, yb1);
        ctx.lineTo(x0, yb0);
        ctx.closePath();
        ctx.fillStyle = d0 + d1 >= 0 ? bullFill : bearFill;
        ctx.fill();
      } else {
        const denom = Math.abs(d0) + Math.abs(d1);
        const t = denom > 0 ? Math.abs(d0) / denom : 0.5;
        const xm = x0 + t * (x1 - x0);
        const ym = ya0 + t * (ya1 - ya0);

        ctx.beginPath();
        ctx.moveTo(x0, ya0);
        ctx.lineTo(xm, ym);
        ctx.lineTo(x0, yb0);
        ctx.closePath();
        ctx.fillStyle = d0 >= 0 ? bullFill : bearFill;
        ctx.fill();

        ctx.beginPath();
        ctx.moveTo(xm, ym);
        ctx.lineTo(x1, ya1);
        ctx.lineTo(x1, yb1);
        ctx.closePath();
        ctx.fillStyle = d1 >= 0 ? bullFill : bearFill;
        ctx.fill();
      }
    }
    return false;
  };
}

export function createSuperTrendRibbonDraw<D = unknown>(): IndicatorDrawCallback<D, number, unknown> {
  const { bullFill, bearFill } = chartPalette.bands.cloud;
  return ({ ctx, chart, indicator, xAxis, yAxis }) => {
    const result = indicator.result as ReadonlyArray<{ supertrendUp?: number; supertrendDown?: number }>;
    const dataList = chart.getDataList();
    const [from, to] = visibleBounds(chart, Math.min(result.length, dataList.length));
    for (let i = Math.max(1, from); i <= to; i += 1) {
      const p0 = result[i - 1];
      const p1 = result[i];
      const c0 = dataList[i - 1]?.close;
      const c1 = dataList[i]?.close;
      if (c0 === undefined || c1 === undefined) continue;

      if (p0?.supertrendUp !== undefined && p1?.supertrendUp !== undefined) {
        const x0 = xAxis.convertToPixel(i - 1);
        const x1 = xAxis.convertToPixel(i);
        ctx.beginPath();
        ctx.moveTo(x0, yAxis.convertToPixel(c0));
        ctx.lineTo(x1, yAxis.convertToPixel(c1));
        ctx.lineTo(x1, yAxis.convertToPixel(p1.supertrendUp));
        ctx.lineTo(x0, yAxis.convertToPixel(p0.supertrendUp));
        ctx.closePath();
        ctx.fillStyle = bullFill;
        ctx.fill();
      } else if (p0?.supertrendDown !== undefined && p1?.supertrendDown !== undefined) {
        const x0 = xAxis.convertToPixel(i - 1);
        const x1 = xAxis.convertToPixel(i);
        ctx.beginPath();
        ctx.moveTo(x0, yAxis.convertToPixel(c0));
        ctx.lineTo(x1, yAxis.convertToPixel(c1));
        ctx.lineTo(x1, yAxis.convertToPixel(p1.supertrendDown));
        ctx.lineTo(x0, yAxis.convertToPixel(p0.supertrendDown));
        ctx.closePath();
        ctx.fillStyle = bearFill;
        ctx.fill();
      }
    }
    return false;
  };
}

function drawDashedHorizontal(
  ctx: CanvasRenderingContext2D,
  width: number,
  y: number,
  color: string,
  dash: [number, number] = [4, 4],
): void {
  if (!Number.isFinite(y)) return;
  const crispY = Math.round(y) + 0.5;
  ctx.save();
  ctx.beginPath();
  ctx.setLineDash(dash);
  ctx.lineWidth = 1;
  ctx.strokeStyle = color;
  ctx.moveTo(0, crispY);
  ctx.lineTo(width, crispY);
  ctx.stroke();
  ctx.restore();
}

export function createReferenceLinesDraw<D>(
  levels: readonly number[],
  isZero = false,
): IndicatorDrawCallback<D, number, unknown> {
  const color = isZero ? chartPalette.bands.oscillator.zeroLine : chartPalette.bands.oscillator.referenceLine;
  return ({ ctx, bounding, yAxis }) => {
    for (const level of levels) {
      drawDashedHorizontal(ctx, bounding.width, yAxis.convertToPixel(level), color);
    }
    return false;
  };
}

export function createOscillatorZoneDraw<D = unknown>(options: {
  lower: number;
  upper: number;
  valueKey?: string;
  zeroLine?: boolean;
}): IndicatorDrawCallback<D, number, unknown> {
  const osc = chartPalette.bands.oscillator;
  return ({ ctx, chart, indicator, bounding, xAxis, yAxis }) => {
    const yUpper = yAxis.convertToPixel(options.upper);
    const yLower = yAxis.convertToPixel(options.lower);
    const topY = Math.min(yUpper, yLower);
    const heightY = Math.abs(yLower - yUpper);

    if (Number.isFinite(topY) && Number.isFinite(heightY) && heightY > 0) {
      ctx.fillStyle = osc.zoneFill;
      ctx.fillRect(0, topY, bounding.width, heightY);
    }
    drawDashedHorizontal(ctx, bounding.width, yUpper, osc.referenceLine);
    drawDashedHorizontal(ctx, bounding.width, yLower, osc.referenceLine);
    if (options.zeroLine) {
      drawDashedHorizontal(ctx, bounding.width, yAxis.convertToPixel(0), osc.zeroLine, [3, 3]);
    }

    if (!options.valueKey) return false;
    const result = indicator.result as ReadonlyArray<Record<string, number | undefined>>;
    const [from, to] = visibleBounds(chart, result.length);
    if (to - from < 1) return false;

    const pts: Array<{ x: number; y: number }> = [];
    const fillClipped = (clipTop: number, clipHeight: number, baselineY: number, fillStyle: string) => {
      if (pts.length < 2 || clipHeight <= 0) return;
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, clipTop, bounding.width, clipHeight);
      ctx.clip();
      ctx.beginPath();
      ctx.moveTo(pts[0]!.x, baselineY);
      for (const pt of pts) ctx.lineTo(pt.x, pt.y);
      ctx.lineTo(pts[pts.length - 1]!.x, baselineY);
      ctx.closePath();
      ctx.fillStyle = fillStyle;
      ctx.fill();
      ctx.restore();
    };

    const flushSegment = () => {
      fillClipped(0, Math.max(0, yUpper), yUpper, osc.overboughtFill);
      fillClipped(yLower, Math.max(0, bounding.height - yLower), yLower, osc.oversoldFill);
      pts.length = 0;
    };

    for (let i = from; i <= to; i += 1) {
      const val = result[i]?.[options.valueKey];
      if (val === undefined || !Number.isFinite(val)) {
        flushSegment();
        continue;
      }
      pts.push({ x: xAxis.convertToPixel(i), y: yAxis.convertToPixel(val) });
    }
    flushSegment();
    return false;
  };
}
