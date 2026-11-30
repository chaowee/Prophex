import type { KLineData } from "klinecharts";

/**
 * 同上下文"数据被换掉"之后,视口怎么还原、窗口变化怎么免重建——两份纯判据。
 *
 * 为什么还原不能再锚"可视左端那一根"调 `scrollToTimestamp`:klinecharts 10 的
 * `scrollToTimestamp` → `scrollToDataIndex` 的落点语义是**把目标贴到视口右缘**
 * (引擎内部 `_lastBarRightSideDiffBarCount = dataIndex - (len - 1)`),不是"保持它
 * 原来的位置"。于是每次重建把视口整体左移约一屏;锚点不在新窗口里时引擎的
 * `binarySearchNearest` 落到 0,视口直接跳到窗口最前端。实测(1307 根窗口、195 根视口):
 * 重建后 [914,1109](左移 198 根);锚点缺失时 [0,188]——后者正是用户看到的
 * "跳到数据补充的起点"。
 */

/**
 * 一次尾段增量最多喂给引擎多少根。喂入走实时通道(每根一次引擎 update + 布局),
 * 30 根以内是毫秒级;更长的缺口(长时间断流后的重连)整表重建一次——跟随态下
 * 重建落地在原地(`planViewportRestore` 的 stay),不可见,只是多付一次指标重算。
 */
export const TAIL_FEED_MAX_BARS = 30;

/** 精确二分:窗口点按 ts 升序(合并入口 `mergeChartResponses` 维护该序)。找不到返回 -1。 */
export function timestampIndex(bars: readonly KLineData[], timestamp: number): number {
  let low = 0;
  let high = bars.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    const ts = bars[mid]!.timestamp;
    if (ts === timestamp) return mid;
    if (ts < timestamp) low = mid + 1;
    else high = mid - 1;
  }
  return -1;
}

/**
 * 一次窗口变化是不是"尾段延伸":前端平移(预算裁剪丢掉的最旧几根)+ 右端追加。
 * 是,则引擎不必整表重建——被裁的前端记入引擎超量账(攒够一窗 shed 一次),
 * 追加的尾段走实时通道逐根并入。返回 null = 不属于这一族(前插、中段改写、
 * 末端被裁、缺口超限),照旧整表重建。
 */
type TailUpdate = { droppedFront: number; bars: KLineData[] };

export function classifyTailUpdate(
  previous: readonly KLineData[],
  next: readonly KLineData[],
  maxFeedBars: number = TAIL_FEED_MAX_BARS,
): TailUpdate | null {
  if (!previous.length || !next.length) return null;
  // 前端只能"不动或变新"(裁剪)。向前扩 = 前插,是另一族:引擎 forward 那条路已经
  // 并过账,React 侧的前插(预热补拉)必须重建才能进引擎——都不归这里管。
  if (next[0]!.timestamp < previous[0]!.timestamp) return null;
  // 旧窗口的末端必须原样出现在新窗口里,且新窗口在它之前的整段与旧窗口的尾段
  // 逐根相同——中段被改写或补了洞(断档自愈)、末端被裁(浏览态保最旧的裁剪)都
  // 不是尾段延伸。
  const lastIndex = timestampIndex(next, previous[previous.length - 1]!.timestamp);
  if (lastIndex < 0) return null;
  let verified = 0;
  while (verified <= lastIndex && verified < previous.length) {
    if (next[lastIndex - verified]!.timestamp !== previous[previous.length - 1 - verified]!.timestamp) return null;
    verified += 1;
  }
  if (verified !== lastIndex + 1) return null;
  const bars = next.slice(lastIndex + 1);
  if (bars.length > maxFeedBars) return null;
  // 接缝处的同 ts 改写会让 droppedFront 多记一根(时间戳对齐的固有歧义):账只被
  // shed 当保守的安全阀读,多记的方向是"提早重建",无害。
  return { droppedFront: previous.length - (lastIndex + 1), bars };
}

/**
 * 重建之后的视口还原计划。三档:
 * - `stay`:跟随态不滚——运行时在 `resetData` 前取当前留白，重建后显式恢复；
 * - `realtime`:首份数据(原语义)或锚点取不到时的显式回落——锚点缺失意味着整窗被换到
 *   另一段,那时 React 侧必已置跟随(`refreshChart` 成功路径),落回当下才与状态一致,
 *   **绝不隐式落到窗口起点**;
 * - `index`:浏览态。锚取**可视右端**那一根(重建前它就在右缘),重建后
 *   `scrollToDataIndex(索引)` 的语义恰好是"贴到右缘"——宽度不变,视口逐根复原。
 */
type ViewportRestorePlan = { kind: "stay" } | { kind: "realtime" } | { kind: "index"; index: number };

export function planViewportRestore(input: {
  previousEmpty: boolean;
  wasAtLatest: boolean;
  anchorTimestamp: number | undefined;
  bars: readonly KLineData[];
}): ViewportRestorePlan {
  if (input.previousEmpty) return { kind: "realtime" };
  if (input.wasAtLatest) return { kind: "stay" };
  if (input.anchorTimestamp === undefined || input.bars.length === 0) return { kind: "realtime" };
  const index = timestampIndex(input.bars, input.anchorTimestamp);
  return index >= 0 ? { kind: "index", index } : { kind: "realtime" };
}
