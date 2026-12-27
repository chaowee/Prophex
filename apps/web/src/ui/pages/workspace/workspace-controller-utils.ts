import { CHART_REQUEST_MAX_LIMIT } from "@/generated/gateway-contracts";
import type { ChartIndicatorInstance } from "@/ui/domains/workspace/chart-panel";

import type { MarketChartResponse } from "@/ui/domains/workspace/market-client";
import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import type { WorkspaceTaskStatus } from "@/ui/streams/task-status-context";

export function isRequestAborted(cause: unknown) {
  return cause instanceof Error && cause.name === "AbortError";
}

export function toWorkspaceTaskStatus(task: TaskResponse | null): WorkspaceTaskStatus {
  if (!task) return "idle";
  if (task.status === "queued" || task.status === "running") return "running";
  if (task.status === "cancelled" && task.finished_at === null) return "cancelling";
  if (task.status === "failed") return "degraded";
  return "idle";
}

/** 显示窗口：首次加载取「显示 + 预热」，每次历史分块固定取这么多根。 */
export const CHART_DISPLAY_LIMIT = 400;

/**
 * 窗口余量（≈ 一屏）。
 *
 * 它是给"窗口会滑动"留的余地：向左滚时新取的旧数据要真的加得进来，往回滚时也要有地方落，
 * 否则每前插一批就得立刻裁一次、每来一批就要整表重建。余量既不是预热根，也不是显示窗口的一部分。
 */
export const CHART_WINDOW_MARGIN = 400;

/**
 * 图表窗口预算 = 显示窗口 + 指标预热根 + 余量。**这是客户端持有的点数，不是"历史还有没有"的判据**：
 * 窗口滑动时总量恒定，最旧的一批被裁掉不等于库里没有更早的 K 线（那件事只由服务端返回的根数决定）。
 *
 * 预热根必须另计：它们排在整个序列的最前面，若计入同一个预算，往右滚时最先被裁掉的
 * 就是它们，指标会退回「算不出来」（图例显示 n/a）的状态。
 */
export function chartWindowBars(warmupBars: number): number {
  return CHART_DISPLAY_LIMIT + Math.max(0, warmupBars) + CHART_WINDOW_MARGIN;
}

/** 指标预热倍数：EMA 从首根播种、递归收敛，1 × period 只够产出第一个值，且端值明显有偏。 */
const WARMUP_PERIOD_MULTIPLIER = 3;

/**
 * 首次与刷新取多少根：显示窗口 + 指标预热（往左滚出来的历史本身就是新视口的预热）。
 * 上限与网关路由的 `le=1000` 成对存在（超了会被 422 挡下）。
 */
export function chartRequestLimit(warmupBars: number): number {
  return Math.min(CHART_DISPLAY_LIMIT + Math.max(0, warmupBars), CHART_REQUEST_MAX_LIMIT);
}

/**
 * 首次加载需要额外往前多取多少根，才能让已启用指标在可见范围内都有值。
 *
 * 取所有实例 `params` 的最大值：周期一定出现在 params 里，所以取 max 只会高估、不会低估。
 * 不维护「哪个参数槽是周期」的映射表——26 个指标的参数含义混杂（MACD 的 slow 是周期、
 * SMA 的第 2 位是权重、BOLL 的第 2 位是倍数、SAR 是 [step, max, ...]），标错就是静默少预热。
 */
export function computeWarmupBars(instances: readonly ChartIndicatorInstance[]): number {
  let maxParam = 0;
  for (const instance of instances) {
    for (const value of instance.params) {
      if (Number.isFinite(value) && value > maxParam) maxParam = value;
    }
  }
  return WARMUP_PERIOD_MULTIPLIER * maxParam;
}

/** 裁剪时保留哪一端。 */
type ChartWindowKeep = "oldest" | "newest";

/**
 * 超出预算时裁掉另一端，返回新响应对象。上限由调用方给出（含预热根，见 chartWindowBars）。
 *
 * 两个方向的取舍：
 * - `newest`（默认）：**跟随最新**时用——窗口右端必须停在当下，
 *   该丢的是最旧的一批。
 * - `oldest`：**用户正在浏览历史**时用——他看的是旧 K 线，最新的几根在屏幕外（它们进窗口
 *   只是因为数组的合并只增不减），所以该丢的是最新那一端：窗口整体向左滑、总量不涨。
 */
export function trimChartPoints(
  response: MarketChartResponse,
  cap: number,
  keep: ChartWindowKeep = "newest",
): MarketChartResponse {
  if (response.points.length <= cap) return response;
  return {
    ...response,
    points: keep === "oldest" ? response.points.slice(0, cap) : response.points.slice(response.points.length - cap),
  };
}

/**
 * 合并图表响应：以 ts 为键去重合并 K 线点。
 * 双方 points 均按 ts 升序（mergeRealtimeChartPoint 依赖该序），
 * 用双指针有序归并（O(n)），避免全量 sort 的 O(n log n)。
 * snapshot_at 语义：最近一次行情事件（实时 kline 或快照推送）的时间戳，
 * 仅用于 freshness/延迟判断，不代表图表数据本身的最后更新时刻。
 *
 * `metadataFrom` 决定合并结果的元数据取哪一方，默认 `incoming`——刷新与实时推进都靠它。
 * **历史前插必须显式传 `current`**：那时的 incoming 是更早的一批，取它会令工具条
 * 「更新时间」(`snapshot_at`) 随每次左滚往回跳。
 */
export function mergeChartResponses(
  current: MarketChartResponse | null,
  incoming: MarketChartResponse,
  options?: { metadataFrom?: "incoming" | "current" },
) {
  if (!current || current.symbol !== incoming.symbol || current.timeframe !== incoming.timeframe) {
    return incoming;
  }
  const a = current.points;
  const b = incoming.points;
  const points: MarketChartResponse["points"] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    const pa = a[i];
    const pb = b[j];
    if (pb !== undefined && (pa === undefined || pb.ts < pa.ts)) {
      points.push(pb);
      j += 1;
    } else if (pa !== undefined && (pb === undefined || pa.ts < pb.ts)) {
      points.push(pa);
      i += 1;
    } else if (pa !== undefined && pb !== undefined) {
      // 同 ts：incoming 覆盖（保持原 Map.set 语义）
      points.push(pb);
      i += 1;
      j += 1;
    } else {
      break; // 理论不可达：while 条件保证至少一方有剩余
    }
  }
  const metadata = options?.metadataFrom === "current" ? current : incoming;
  return { ...metadata, points };
}

/** Merge the active streamed candle without re-sorting the entire chart. */
export function mergeRealtimeChartPoint(
  current: MarketChartResponse | null,
  incoming: Pick<MarketChartResponse, "symbol" | "timeframe"> & {
    point: MarketChartResponse["points"][number];
    snapshotAt: string;
  },
): MarketChartResponse | null {
  if (!current || current.symbol !== incoming.symbol || current.timeframe !== incoming.timeframe) {
    return current;
  }
  const lastIndex = current.points.length - 1;
  const lastPoint = current.points[lastIndex];
  if (!lastPoint || lastPoint.ts < incoming.point.ts) {
    return { ...current, points: [...current.points, incoming.point], snapshot_at: incoming.snapshotAt };
  }
  if (lastPoint.ts === incoming.point.ts) {
    const points = [...current.points];
    points[lastIndex] = incoming.point;
    return { ...current, points, snapshot_at: incoming.snapshotAt };
  }
  return mergeChartResponses(current, { ...current, points: [incoming.point], snapshot_at: incoming.snapshotAt });
}

/** 实时那一根与当前窗口的关系。**判据全在数据上**——`following` 是视口语义，不参与"收不收数据"。 */
type RealtimeMergeVerdict = "replace" | "append" | "sync" | "drop";

/**
 * 这一根实时 K 线该怎么处理：
 *
 * - **同 ts**：替换最后一根（窗口里已经有它，只是值新了）；
 * - **相邻一格**：追加——"跟随"的常态，也是**浏览历史时仍然照收**的依据：视口由用户控制，
 * 数据不该因此停更（拿 `following` 当门，浏览态把整条流丢弃）；
 * - **其余前进**（跳一格以上）：这一根不并，**对账一次**——窗口右端落后于库（短暂流中断、
 * 队列丢事件、合并被守门拒绝都会走到这）。对账读的是**库**（fill=false 的纯本地读），
 * 换上的本来就是库里那段，不存在"两段之间接出编造的连续"；这一根的值随之而来。
 * - **倒退**（比窗口最后一根还旧）：丢弃——窗口领先于它，无事可做。
 *
 * 间隔由窗口最后两根现算；窗口只有一根时判不出间隔，按"对账"处理（一次本地读，无害）。
 */
export function realtimeMergeVerdict(points: Array<{ ts: string }>, incomingTs: string): RealtimeMergeVerdict {
  const last = points.at(-1);
  if (!last) return "append";
  const incoming = Date.parse(incomingTs);
  const lastMs = Date.parse(last.ts);
  if (!Number.isFinite(incoming) || !Number.isFinite(lastMs)) return "drop";
  if (incoming === lastMs) return "replace";
  const gapMs = incoming - lastMs;
  if (gapMs < 0) return "drop";
  const previous = points.at(-2);
  const intervalMs = previous ? lastMs - Date.parse(previous.ts) : Number.NaN;
  if (!Number.isFinite(intervalMs) || intervalMs <= 0) return "sync";
  return gapMs === intervalMs ? "append" : "sync";
}

/**
 * 把一根 K 线的 ts 归一成**与 REST 窗口同一序列化写法**（秒精度、`Z` 后缀）。
 *
 * 两个边界的写法不一致：REST 载荷是 `…:00Z`，实时帧是 `…:00+00:00`。合并族
 * （`mergeChartResponses` / `mergeRealtimeChartPoint`）以 ts **字符串**为键——两种写法
 * 不归一的话，同一根 K 会被当成两根，帧被插到旧键前面，窗口右端永远停在 REST 的旧键上，
 * 图冻住而每一次合并都"成功"（见 `realtimeMergeVerdict` 顶部）。K 线开盘时间都是整秒，
 * 毫秒恒为 0，剥掉即可。
 */
export function normalizePointTs(ts: string): string {
  const ms = Date.parse(ts);
  if (!Number.isFinite(ms)) return ts;
  return new Date(ms).toISOString().replace(".000Z", "Z");
}

/**
 * 一帧行情里**属于这个标的**的现价：`@ticker` 取 `price`，`@kline` 取那一根的收盘价
 * （等于当下成交价）。周期不参与判断——价与周期无关，换周期那一瞬的帧也照样是当下现价。
 *
 * 为什么两条流都要认：`@ticker` 实测**约 2 秒**才推一条（文档写 1 秒；实测 57/57 条间隔落在
 * 1906–2109ms），`@kline` 约 0.33 秒一条。只听 ticker 的读数因此最多落后主图 2 秒——快速行情里
 * 就是几十美元（实测 |两条流的价差| ≥ 22 美元的瞬间占 4.7%）。两条流同写一处、**谁后到谁算**，
 * 顶部现价、侧栏那一行与图上那根成形 K 线就取自同一帧（TV 的图例价与蜡烛也是同源）。
 */
export function liveFramePrice(event: MarketStreamEvent, symbol: string): { symbol: string; price: string } | null {
  if (event.type === "ticker" && event.symbol === symbol) return { symbol: event.symbol, price: event.price };
  if (event.type === "kline" && event.symbol === symbol) return { symbol: event.symbol, price: event.point.close };
  return null;
}

/** 一屏里的一段洞：首根缺失 K 线的开盘时间 + 根数 + 网格。 */
interface WindowHole {
  /** 首个缺的那一根的开盘时间。 */
  start: string;
  /** 缺几根（按推断出来的网格算）。 */
  missing: number;
  /** 推断出来的网格（同一个洞内的相邻缺失根间隔）。 */
  gridMs: number;
}

/**
 * 这一屏里的**每一段**洞。
 *
 * 引擎按下标等距画 K 线，所以**洞在图上看起来就是连续行情**——"有没有洞"必须由数据说出来，
 * 否则用户看到的就是一段编出来的走势。
 *
 * 网格取窗口里**出现次数最多的那个步长**（并列取小的）：不用"最后两根的差"（那一格的差本身
 * 可能就是洞，洞被当成网格就再也看不出来），也不用最小步长（窗口最后一根偶尔偏格——切换周期
 * 那一帧的错标——会把整屏正常步长全判成洞）。**非整数倍的步长不猜**：说不清就不报，
 * 与"未知不许洗成结论"同一条。少于三根时判不出网格，返回 `[]`（"不知道"不等于"没有洞"）。
 *
 * **它是交叉校验，不是结论的来源**：屏幕上说出口的缺口来自网关的**声明**（`market-client` 的
 * `coverage`）。这里算出来的洞与声明对不上——那说明契约被破坏了——屏幕上只报事实、不报原因。
 */
export function windowHoles(points: Array<{ ts: string }>): WindowHole[] {
  if (points.length < 3) return [];
  const steps: number[] = [];
  for (let index = 1; index < points.length; index += 1) {
    const step = Date.parse(points[index]!.ts) - Date.parse(points[index - 1]!.ts);
    if (Number.isFinite(step) && step > 0) steps.push(step);
  }
  const counts = new Map<number, number>();
  for (const step of steps) counts.set(step, (counts.get(step) ?? 0) + 1);
  let gridMs = 0;
  for (const [step, count] of counts) {
    const best = counts.get(gridMs) ?? -1;
    if (count > best || (count === best && step < gridMs)) gridMs = step;
  }
  if (gridMs <= 0) return [];
  const holes: WindowHole[] = [];
  for (let index = 1; index < points.length; index += 1) {
    const previous = points[index - 1]!;
    const current = points[index]!;
    const step = Date.parse(current.ts) - Date.parse(previous.ts);
    if (!Number.isFinite(step) || step <= gridMs || step % gridMs !== 0) continue;
    const missing = step / gridMs - 1;
    const start = new Date(Date.parse(previous.ts) + gridMs).toISOString();
    holes.push({ start, missing, gridMs });
  }
  return holes;
}

/**
 * 历史加载的锚点：**它必须来自这一屏自己的那份数据**（`chart.symbol` / `chart.timeframe`），
 * 不是"当前选中的上下文"——换周期那一瞬两者会错开一格：`chart` 还是上一周期那一屏，而选中的周期
 * 已经变了。拿它当 `endTime` 会取回一段与新屏**不相交**的远古数据（网关日志里的实证：1h 的请求带着
 * 15m 的 `09-16T01:45`，而 `:45` 在 1h 网格上根本不存在）
 *
 * 返回 `null` = 这次不该发请求；调用方按"**还没取**"处理，**不是**"没有更早的"。
 */
export function historyAnchor(
  anchor: { symbol: string; timeframe: string; ts: string } | null,
  context: { symbol: string; timeframe: string },
): string | null {
  if (!anchor) return null;
  if (anchor.symbol !== context.symbol || anchor.timeframe !== context.timeframe) return null;
  return anchor.ts;
}

/**
 * 是否该为当前选中的报告读一次详情。这是详情读取的**唯一触发点**的判断。
 *
 * 三条例外的来历：
 * - 删除会先清掉详情缓存，此时"选中但无缓存"又成立：不排除已删除的 id，复读效应会立刻为一个
 * 刚删掉的报告再发一次请求，网关只能回 404（实机日志：`DELETE .../rpt_x` 紧跟 `GET .../rpt_x 404`）。
 * - 已有缓存且未被作废时不必再读。`refreshReports` 里另有一处"顺手读一次"，与这里的复读
 * 效应各发一次，一次挂载白跑一份详情请求——只剩这一处。
 * - `needsRefresh` 由调用方显式给出：任务落地后报告可能在**原地更新**，而列表里的 `updated_at`
 * 未必已经反映出来，所以那种情况是"作废缓存"，不能靠比对时间戳来判断。
 * - `alreadyAttempted` 是"这次会话里已经为它发过一次请求了"（**成功或失败都算**）。少了它，
 * 一次**失败**的详情读取之后"选中但无缓存"仍然成立，而调用方那边每次请求都会写一次状态 ⇒
 * 每一次渲染都再发一次（实机表现就是 React 的 `Maximum update depth exceeded`）。
 * 用户显式重试走的是直接调 `loadReportDetails` 那条路，不经过这里。
 */
export function shouldLoadReportDetail(input: {
  selectedReportId: string;
  hasDetail: boolean;
  needsRefresh: boolean;
  deletedReportIds: ReadonlySet<string>;
  alreadyAttempted?: boolean;
}) {
  if (input.alreadyAttempted && !input.needsRefresh) return false;
  return (
    input.selectedReportId !== "" &&
    (!input.hasDetail || input.needsRefresh) &&
    !input.deletedReportIds.has(input.selectedReportId)
  );
}

/**
 * 行情源可用性的最终结论：有载荷就用载荷自带的；没有载荷时退回诊断结论。
 *
 * 退回这一层是必要的：诊断已经判过"可用/不可用"时，面板不该再说"正在确认行情源"
 *——那是"未知"，不是"加载中"。`null` 只在诊断也没有结论时才出现。
 */
export function resolveMarketAvailability(input: {
  chartAvailable?: boolean | null;
  detailAvailable?: boolean | null;
  marketUnavailable: boolean | null;
}): boolean | null {
  if (input.chartAvailable != null) return input.chartAvailable;
  if (input.detailAvailable != null) return input.detailAvailable;
  return input.marketUnavailable === null ? null : !input.marketUnavailable;
}

export function isActiveTask(task: TaskResponse | null) {
  return (
    task?.status === "queued" ||
    task?.status === "running" ||
    (task?.status === "cancelled" && task.finished_at === null)
  );
}
