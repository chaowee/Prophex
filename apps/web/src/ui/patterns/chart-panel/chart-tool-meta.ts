import { REQUIRED_ASSET_ANCHOR_COUNTS, type ChartAssetKind } from "@/generated/gateway-contracts";

/**
 * 绘图工具单一元信息表（overlay 名 / 所需锚点数 / 绘制指引 / 中文名）。
 * `requiredAnchors` 直接引用跨端契约 `REQUIRED_ASSET_ANCHOR_COUNTS`，消除双端手抄分叉。
 */
export const TOOL_META: Record<
  ChartAssetKind,
  {
    overlayName: string;
    requiredAnchors: number;
    instruction: string;
    label: string;
  }
> = {
  horizontal_line: {
    overlayName: "prophexHorizontalLine",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.horizontal_line,
    instruction: "点击图表确定价格",
    label: "水平线",
  },
  vertical_line: {
    overlayName: "prophexVerticalLine",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.vertical_line,
    instruction: "点击图表确定时间",
    label: "垂直线",
  },
  trend_line: {
    overlayName: "prophexTrendLine",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.trend_line,
    instruction: "依次点击起点、终点",
    label: "趋势线",
  },
  ray: {
    overlayName: "prophexRayLine",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.ray,
    instruction: "依次点击起点、方向点",
    label: "射线",
  },
  parallel_channel: {
    overlayName: "prophexParallelChannel",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.parallel_channel,
    instruction: "依次点击起点、终点、宽度位置",
    label: "平行通道",
  },
  anchored_vwap: {
    overlayName: "prophexAnchoredVwap",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.anchored_vwap,
    instruction: "点击关键 K 线定锚起点",
    label: "锚定 VWAP",
  },
  rectangle: {
    overlayName: "prophexRectangle",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.rectangle,
    instruction: "依次点击左上、右下",
    label: "矩形区域",
  },
  fibonacci_retracement: {
    overlayName: "prophexFibonacciRetracement",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.fibonacci_retracement,
    instruction: "依次点击高低两点",
    label: "斐波那契回撤",
  },
  fibonacci_extension: {
    overlayName: "prophexFibonacciExtension",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.fibonacci_extension,
    instruction: "依次点击起点、终点、回撤点",
    label: "斐波那契扩展",
  },
  text: {
    overlayName: "prophexText",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.text,
    instruction: "点击图表落点后输入文本",
    label: "文本",
  },
  arrow: {
    overlayName: "prophexArrow",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.arrow,
    instruction: "依次点击起点、箭头终点",
    label: "箭头",
  },
  marker: {
    overlayName: "prophexMarker",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.marker,
    instruction: "点击图表落点后输入标记",
    label: "标记",
  },
  measure: {
    overlayName: "prophexMeasure",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.measure,
    instruction: "依次点击起点、终点",
    label: "测量",
  },
  risk_reward: {
    overlayName: "prophexRiskReward",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.risk_reward,
    instruction: "依次点击入场、目标、止损",
    label: "风险收益比",
  },
  harmonic: {
    overlayName: "prophexHarmonic",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.harmonic,
    instruction: "依次点击 X、A、B、C、D 五个点",
    label: "谐波",
  },
  pattern_outline: {
    overlayName: "prophexPatternBounds",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.pattern_outline,
    instruction: "先点上线两个触点，再点下线两个触点",
    label: "形态轮廓",
  },
  gann_fan: {
    overlayName: "prophexGannFan",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.gann_fan,
    instruction: "先点原点，再点尺度点（两点定 1×1）",
    label: "江恩角度线",
  },
  fibonacci_fan: {
    overlayName: "prophexFibonacciFan",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.fibonacci_fan,
    instruction: "先点原点，再点趋势点",
    label: "斐波那契扇形",
  },
  elliott_impulse: {
    overlayName: "prophexElliottImpulse",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.elliott_impulse,
    instruction: "依次点击 1、2、3、4、5 五个点",
    label: "艾略特推动浪",
  },
  elliott_correction: {
    overlayName: "prophexElliottCorrection",
    requiredAnchors: REQUIRED_ASSET_ANCHOR_COUNTS.elliott_correction,
    instruction: "依次点击 A、B、C 三个点",
    label: "艾略特修正浪",
  },
};

/**
 * 绘制中的逐步指引：第 N 步说什么由锚点语义决定，静态 `instruction` 是它的回落。
 */
export const TOOL_STEP_INSTRUCTIONS: Partial<Record<ChartAssetKind, readonly string[]>> = {
  parallel_channel: ["点击起点", "点击终点", "点击宽度位置"],
  fibonacci_extension: ["点击起点", "点击终点", "点击回撤点"],
  risk_reward: ["点击入场位", "点击目标位", "点击止损位"],
  harmonic: ["点击 X（起点）", "点击 A", "点击 B", "点击 C", "点击 D（终点）"],
  pattern_outline: ["点击上线第一个触点", "点击上线第二个触点", "点击下线第一个触点", "点击下线第二个触点"],
  gann_fan: ["点击原点", "点击尺度点：两点定 1×1 的斜率"],
  fibonacci_fan: ["点击原点", "点击趋势点：定扇形的 100% 方向"],
  elliott_impulse: ["点击 1", "点击 2", "点击 3", "点击 4", "点击 5"],
  elliott_correction: ["点击 A", "点击 B", "点击 C"],
};
