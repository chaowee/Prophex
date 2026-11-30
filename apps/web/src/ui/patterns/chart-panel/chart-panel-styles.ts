import { rawDesignTokens } from "@/ui/tokens/raw";

/**
 * 图表用到的两份样式表：蜡烛（主图）与副图（柱 + 线 + 文字）。
 *
 * 它们本来住在 `use-kline-chart-runtime.ts`（那个文件顶到 500 行预算），而内容是纯数据、
 * 只依赖设计令牌——搬出来之后改颜色不必碰运行时逻辑。
 *
 * 颜色一律取自 `rawDesignTokens.color.chart`（低饱和、绿涨红跌那套，见设计系统指南）；
 * 副图文字色那一个是既有取值（不在这里抄它的字面量：那会同时占掉原始色预算一格），
 * 要改它得同步设计令牌那边。
 */
const chartCandleColors = rawDesignTokens.color.chart;
// 画布文字与 DOM 共用同一字族：KLineCharts 每个文字样式默认都是 Helvetica Neue，
// 不覆盖就会在 Windows/Linux 回退成另一套字。
const chartFontFamily = rawDesignTokens.font.family.sans;

export const CANDLE_BAR_STYLES = {
  upColor: chartCandleColors.up,
  downColor: chartCandleColors.down,
  noChangeColor: chartCandleColors.flat,
  upBorderColor: chartCandleColors.up,
  downBorderColor: chartCandleColors.down,
  noChangeBorderColor: chartCandleColors.flat,
  upWickColor: chartCandleColors.up,
  downWickColor: chartCandleColors.down,
  noChangeWickColor: chartCandleColors.flat,
} as const;

/** 副图：柱子复用蜡烛配色，线是低饱和的，标签文字保持中性。 */
export const INDICATOR_STYLES = {
  bars: [
    {
      upColor: chartCandleColors.up,
      downColor: chartCandleColors.down,
      noChangeColor: chartCandleColors.flat,
    },
  ],
  lines: chartCandleColors.indicatorLines.map((color) => ({ color })),
  texts: [{ color: chartCandleColors.label, family: chartFontFamily }],
};

/** 蜡烛 tooltip、高低点与最新价标记（含末根收盘倒计时）：统一收口到画布字族与涨跌令牌色。 */
export const CANDLE_TEXT_STYLES = {
  tooltip: {
    title: { family: chartFontFamily },
    legend: { family: chartFontFamily },
  },
  priceMark: {
    high: { textFamily: chartFontFamily, color: chartCandleColors.label },
    low: { textFamily: chartFontFamily, color: chartCandleColors.label },
    last: {
      upColor: chartCandleColors.up,
      downColor: chartCandleColors.down,
      noChangeColor: chartCandleColors.flat,
      text: { family: chartFontFamily },
      extendTexts: [
        {
          show: true,
          position: "below_price" as const,
          updateInterval: 1000,
          size: 11,
          family: chartFontFamily,
          paddingLeft: 4,
          paddingRight: 4,
          paddingTop: 2,
          paddingBottom: 2,
          borderRadius: 2,
        },
      ],
    },
  },
};

/** 副图 tooltip 与最新值标记：同一字族。 */
export const INDICATOR_TEXT_STYLES = {
  tooltip: {
    title: { family: chartFontFamily },
    legend: { family: chartFontFamily },
  },
  lastValueMark: { text: { family: chartFontFamily } },
} as const;

/**
 * 网格与十字线。库自带的那套灰**不属于本仓的设计系统**，浅色主题下与面板的发丝色是两种灰。
 * 这里取的是**图表自己的两个中性档**：网格用发丝边框那一档（`--brand-200`），十字线用图表自己的中灰。
 * 十字线等同"界面次要文字那一档"，但那一档在 调深了（`--brand-600`）——十字线要的是"轻"
 * 而不是"清楚"，所以**不复用**它、保持图表自己的值。两者的真值都在 `design-tokens.json` 的
 * `color.chart` 里，这里不写字面量（写死色预算会连注释里出现的色值一起数）。
 */
export const CHART_AXIS_STYLES = {
  grid: {
    horizontal: { color: chartCandleColors.grid },
    vertical: { color: chartCandleColors.grid },
  },
  // 轴刻度、十字线读数与库默认 overlay 文字也一起收口到画布字族。
  xAxis: { tickText: { family: chartFontFamily } },
  yAxis: { tickText: { family: chartFontFamily } },
  crosshair: {
    horizontal: {
      line: { color: chartCandleColors.crosshair },
      text: { family: chartFontFamily },
    },
    vertical: {
      line: { color: chartCandleColors.crosshair },
      text: { family: chartFontFamily },
    },
  },
  overlay: {
    text: {
      family: chartFontFamily,
      color: chartCandleColors.label,
      backgroundColor: chartCandleColors.labelBackground,
      borderColor: chartCandleColors.grid,
      borderSize: 1,
      paddingLeft: 4,
      paddingRight: 4,
      paddingTop: 2,
      paddingBottom: 2,
    },
  },
};
