import { suggestionKeyOf, suggestionSideKeyOf } from "./chart-suggestion-key";
import type { ParsedChartPoint, ReportChartSuggestion } from "./chart-types";

/**
 * 报告方案的**图框**：同一份报告里**同一个方向**（`side`）的入场 / 失效 / 目标三条
 * 齐全时，与其在图上落三条横线，不如给它们一个"多远、盈亏各占多少空间"的框——那正是这张图
 * 要说的事。一份报告可以同时有多头、空头两套计划，那是两个框。
 *
 * **宽度按固定根数向右投射**，不读锚点的 x：三个价位的锚点时间几乎一样（都是报告时点），
 * 照着画在日图上是亚像素宽的一条缝，在周图上更看不出来。投射 `PLAN_BOX_BARS` 根之后，框的宽窄
 * 跟着缩放走，读者一眼看出"目标比失效远多少"。
 *
 * 投射算在 **overlay 内部**（[`planBoxHorizontalBounds`]，按 `chart.getBarSpace` 的每根像素宽），
 * 于是**预览与接受后的那个对象走同一条路**：前者带着三个已经分开的 x，后者三个锚点同一时刻
 * （x 相）——两边都得到同一个框。这正是把 记的"预览形状 ≠ 接受后形状"消掉的那一步。
 *
 * **缺一条就不画框**（`planBoxPreviews` 返回空）：三条里少一条时那个框没有意义——那说明这份报告
 * 没有完整的方案，退回三条横线（由调用方照旧渲染）。不猜、不拿别的价位数顶上。
 */
export const PLAN_BOX_BARS = 16;

/** 框的覆盖层名字，与 `TOOL_META` 里那些无关（它只出现在预览那一路，见 `overlayNameForSuggestion` 的说明）。 */
export const PLAN_BOX_OVERLAY_NAME = "prophexPlanBox";

/** 预览用点：与其余 overlay 一样按**时间戳**给（换算由 klinecharts 做）。 */
type PlanBoxPoint = { timestamp: number; value: number };

type Point = { x: number; y: number };
type Bounding = { width: number; height: number };

interface PlanBoxPreview {
  reportId: string;
  /** 这个框代表哪套计划：一份报告可以同时有多头、空头两套，各画各的框。 */
  side: Exclude<ReportChartSuggestion["side"], "none">;
  suggestionKeys: [string, string, string];
  entry: string;
  invalidation: string;
  target: string;
  enterStyle: Record<string, unknown>;
  /** 点框时打开的那一条建议（三条里只有入场那一条能代表这个框）。 */
  entrySuggestion: ReportChartSuggestion;
  /** 三个价位用的锚点时刻（报告时点）：它决定框画在哪一根上。 */
  leftTime: number;
  /** 报告时点在窗口里的下标（由调用方在解析后的 K 线上找）；找不到就不画框。 */
  leftIndex: number;
}

/** 三条齐全才合成一个框；少一条就不产出——**不猜**。 */
export function planBoxPreviews(
  visible: ReportChartSuggestion[],
  parsedData: ParsedChartPoint[],
): { previews: PlanBoxPreview[]; consumedKeys: Set<string> } {
  const previews: PlanBoxPreview[] = [];
  const consumedKeys = new Set<string>();
  if (parsedData.length === 0) return { previews, consumedKeys };

  // 分组键是**报告 + 方向**：按报告分组时，一份报告的两套计划会挤进同一个框，
  // 而 `firstPriced` 只挑得出第一条——另一套的三个价位既不上图也不报错。
  const byPlan = new Map<
    string,
    { side: Exclude<ReportChartSuggestion["side"], "none">; items: ReportChartSuggestion[] }
  >();
  for (const suggestion of visible) {
    if (suggestion.side === "none") continue;
    const key = suggestionSideKeyOf(suggestion);
    const bucket = byPlan.get(key);
    if (bucket) bucket.items.push(suggestion);
    else byPlan.set(key, { side: suggestion.side, items: [suggestion] });
  }

  for (const { side, items } of byPlan.values()) {
    const entry = firstPriced(items, "entry");
    const invalidation = firstPriced(items, "invalidation");
    const target = firstPriced(items, "target");
    if (!entry || !invalidation || !target) continue;
    // 报告那一根认不出来（时点早于窗口第一根）就**整框不画**：兜底到"最右那根"会让
    // 用户在往回翻历史时看到框挂在最新一根上——一个与这份报告无关的位置。
    const located = anchorIndex(entry, parsedData);
    if (located === null) continue;
    previews.push({
      reportId: entry.report_id,
      side,
      suggestionKeys: [entry.suggestion_key, invalidation.suggestion_key, target.suggestion_key],
      entry: priceOf(entry),
      invalidation: priceOf(invalidation),
      target: priceOf(target),
      // 框沿用**入场那一条的样式**（它与其余建议同一族）：不给样式的话，框会落到
      // `toSuggestionOverlayStyles({})` 的默认值上，与图上那三条横线长得不像是一家。
      enterStyle: entry.style,
      entrySuggestion: entry,
      leftTime: Date.parse(entry.anchors[0]?.time ?? "") || 0,
      leftIndex: located,
    });
    for (const suggestion of [entry, invalidation, target]) {
      consumedKeys.add(suggestionKeyOf(suggestion));
    }
  }
  return { previews, consumedKeys };
}

/**
 * 框的三个点：入场与失效落在左端、目标落在右端——**三个点同一个时刻**，宽度由 overlay 投射。
 *
 * 顺序不能改：`riskRewardFigures` 读的是 `[入场, 目标, 止损]`，左端取 `min(入场.x, 目标.x)`、
 * 右端取 `max(...)`。
 */
export function planBoxPoints(preview: PlanBoxPreview): PlanBoxPoint[] {
  if (![preview.entry, preview.invalidation, preview.target].every(isReadablePrice)) return [];
  return [
    { timestamp: preview.leftTime, value: Number(preview.entry) },
    { timestamp: preview.leftTime, value: Number(preview.target) },
    { timestamp: preview.leftTime, value: Number(preview.invalidation) },
  ];
}

/**
 * 框的左右两端（像素）：左端取三个点的最小 x，右端**按 `PLAN_BOX_BARS` 根投射**，
 * 再收进画布右缘。
 *
 * 为什么投射在渲染期算（而不是把右端写进点位）：同一份形状要服务两条路——预览那一路的三个点
 * 已经分开，存下来的对象那三个锚点同一时刻（x 相）。按"每根像素宽 × 根数"在渲染期投射，
 * 两条路得到同一个框；写死 x 的则只能服务其中一条。
 *
 * 收进右缘那一步也有代价：屏幕装不下 16 根时，框的宽度不再代表 16 根（那句话写在 里）。
 */
export function planBoxHorizontalBounds(
  coordinates: Point[],
  barSpace: number,
  bounding?: Bounding,
): { left: number; right: number } | null {
  if (coordinates.length === 0) return null;
  const left = Math.min(...coordinates.map((point) => point.x));
  const current = Math.max(...coordinates.map((point) => point.x));
  const projected = left + PLAN_BOX_BARS * Math.max(barSpace, 0);
  const limit = bounding ? Math.max(0, bounding.width - 2) : Number.POSITIVE_INFINITY;
  const right = Math.min(Math.max(current, projected), limit);
  // 至少留 1px：零宽的框在图上什么都看不见，而"看不见的框"与"没画框"是两件事。
  return { left, right: Math.max(right, left + 1) };
}

function firstPriced(
  items: ReportChartSuggestion[],
  kind: ReportChartSuggestion["kind"],
): ReportChartSuggestion | null {
  return items.find((item) => item.kind === kind && isReadablePrice(priceOf(item))) ?? null;
}

/** 空串**不是** 0：`Number("")` 是 0 且有限，只看 `Number.isFinite` 会把"没有价格"收成"价格为零"，
 * 于是图上出现一个底边贴在 0 上的框。两个判据缺一不可。 */
function isReadablePrice(price: string): boolean {
  return price.trim() !== "" && Number.isFinite(Number(price));
}

function priceOf(suggestion: ReportChartSuggestion): string {
  return suggestion.raw_value.price ?? "";
}

/**
 * 报告时点在图上落在**哪一根**：不晚于它的最后一根。
 *
 * 不能要求时间相等——锚点时间是**报告落库那一刻的墙钟**（`report.updated_at`，带微秒），
 * 而 K 线时间是整点开盘时刻，两者永不相等。逐毫秒相等只会造出死代码，
 * 框恒挂在**最右那一根**上：看旧报告时它落在屏外右侧，往回翻历史时更看不见，而
 * `?? parsedData.length - 1` 那条退化支才是常态——用例夹具手工对齐了时间，把死支掩盖成了主路径。
 *
 * 返回 `null` 只有一种情形：报告时点在窗口第一根**之前**（用户在往回翻，报告那一根已经滚出
 * 左缘）。那时整框不画——它本来也在屏外，而"把它安到第一根上"是编出来的位置。
 */
function anchorIndex(suggestion: ReportChartSuggestion, parsedData: ParsedChartPoint[]): number | null {
  const time = suggestion.anchors[0]?.time;
  if (!time) return null;
  const target = Date.parse(time);
  if (!Number.isFinite(target)) return null;
  let found: number | null = null;
  for (const [index, point] of parsedData.entries()) {
    if (point.time > target) break;
    found = index;
  }
  return found;
}
