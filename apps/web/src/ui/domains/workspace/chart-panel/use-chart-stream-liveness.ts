import { useCallback, useEffect, useRef, useState } from "react";

import { usePollScheduler } from "@/ui/lib/use-polling";

const STALE_THRESHOLD_MS = 5_000;
// 越过阈值之后真正"回来"的那件事是**又收到一条推送**；"已恢复实时行情"是在替原因下结论——
// 而这段安静也可能只是这个交易对没人成交（这道阈值量的是"多久没收到"，不是"哪里坏了"）。
const RECOVERED_MESSAGE = "已收到新的实时推送";

/**
 * 实时流活性：延迟徽章（仅跨越阈值或延迟期间才更新 clockMs，避免每秒重渲染）
 * 与"从延迟态恢复实时"的一次性播报。
 *
 * 计时起点是**本交易对本周期上一条推送到达的时刻**，所以这一格说的是"多久没收到新东西"，
 * 不含任何"流断了"的判断——冷门对子与整段静市都会走到同一格。
 *
 * 门用的是**流是否连着**，不是那句显示文案：这里写 `snapshotLabel === "实时流"`，
 * 于是改一次文案就把延迟检测静默关掉（要禁的形状）。
 */
export function useChartStreamLiveness(options: {
  streamConnected: boolean;
  streamLastEventAt: string | null;
  /** 图上**真的**进过一次数据的时刻（并入成功 / 窗口加载成功）；`null` = 这一屏还没进过。 */
  chartAdvancedAt?: string | null;
}): {
  recoveredMessage: string | null;
  streamDelaySeconds: number;
  streamIsStale: boolean;
  /**
   * "K 线帧在到、但图没前进"的秒数；`null` = 没这回事（或还没资格下结论）。
   *
   * 两侧比的都是**帧**的时间：`streamLastEventAt` 只由 kline 帧盖，所以冷市（没人成交、
   * 也就没有 kline 帧）不会走到这里——那种情况由 `streamIsStale` 先说清楚。
   * 它存在是因为"收到帧"与"屏幕上真的变了"是两件事：帧到了却全被丢掉（窗口落后、自愈被冷却挡住）
   * 时，三处读数会一起说"实时"，而图是冻的。
   */
  chartStalledSeconds: number | null;
} {
  const { streamConnected, streamLastEventAt, chartAdvancedAt = null } = options;
  const scheduler = usePollScheduler();
  const [clockMs, setClockMs] = useState(() => Date.now());
  const staleStateRef = useRef(false);
  const stalledStateRef = useRef(false);
  const wasStaleRef = useRef(false);
  const [recoveredMessage, setRecoveredMessage] = useState<string | null>(null);
  // 最新事件时间戳只经 ref 递给定时器：判定周期固定 1s，推送本身不该进 effect 依赖。
  //（推送进了依赖的话，每来一笔就 clearInterval + setInterval——
  //  行情活跃时等于每秒重建几十次定时器，而每次重建都还要立刻补一次 sync。）
  const streamTimestampRef = useRef(Number.NaN);
  const advancedTimestampRef = useRef(Number.NaN);

  const sync = useCallback(() => {
    if (!streamConnected) {
      // 不在实时流上就没有"延迟"可言：不 setClockMs，否则界面永远不显示延迟，
      // 只是每秒白重渲染一遍。
      staleStateRef.current = false;
      stalledStateRef.current = false;
      return;
    }
    const timestamp = streamTimestampRef.current;
    const advanced = advancedTimestampRef.current;
    const hasTimestamp = Number.isFinite(timestamp);
    const now = Date.now();
    const nextStale = hasTimestamp && now - timestamp > STALE_THRESHOLD_MS;
    // "帧在到、但图没前进"：只有两侧都量得出来时才判（`advanced` 缺席 = 这一屏还没进过数据，
    // 那是"首屏还在加载"，不是"图冻着"）。
    const nextStalled = !nextStale && hasTimestamp && Number.isFinite(advanced) && now - advanced > STALE_THRESHOLD_MS;
    const changed = nextStale !== staleStateRef.current || nextStalled !== stalledStateRef.current;
    staleStateRef.current = nextStale;
    stalledStateRef.current = nextStalled;
    if (changed || nextStale || nextStalled) setClockMs(now);
  }, [streamConnected]);

  // 新推送到达 / 图前进了一次：先落 ref 再立刻判一次，跨越阈值不必等下一个 tick。
  useEffect(() => {
    streamTimestampRef.current = streamLastEventAt ? Date.parse(streamLastEventAt) : Number.NaN;
    advancedTimestampRef.current = chartAdvancedAt ? Date.parse(chartAdvancedAt) : Number.NaN;
    sync();
  }, [chartAdvancedAt, streamConnected, streamLastEventAt, sync]);

  // 挂载期唯一的一个定时器：只读上面的 ref，因此不随推送重建，卸载时随 effect 清掉。
  // 延迟徽章是本地界面读数，不随网关离线暂停。
  useEffect(() => {
    return scheduler.scheduleInterval(sync, 1_000, {
      pauseWhenHidden: true,
      pauseWhenGatewayOffline: false,
      runOnResume: true,
    });
  }, [scheduler, sync]);

  const streamTimestampMs = streamLastEventAt ? Date.parse(streamLastEventAt) : Number.NaN;
  const streamIsStale =
    streamConnected && Number.isFinite(streamTimestampMs) && clockMs - streamTimestampMs > STALE_THRESHOLD_MS;
  const streamDelaySeconds = Number.isFinite(streamTimestampMs)
    ? Math.max(0, Math.floor((clockMs - streamTimestampMs) / 1_000))
    : 0;
  const advancedMs = chartAdvancedAt ? Date.parse(chartAdvancedAt) : Number.NaN;
  const chartStalledSeconds =
    streamConnected &&
    Number.isFinite(streamTimestampMs) &&
    !streamIsStale &&
    Number.isFinite(advancedMs) &&
    clockMs - advancedMs > STALE_THRESHOLD_MS
      ? Math.max(0, Math.floor((clockMs - advancedMs) / 1_000))
      : null;

  // 从延迟态恢复实时时，经 HUD 的 aria-live 区域播报一次。
  // 离开实时流（换到 REST 补洞）**不算恢复**——那时 `streamIsStale` 也会变 false，
  // 少这一道判断就会在断流那一刻播一句"已收到新的实时推送"。
  // `streamLastEventAt` 被清空（换交易对/换周期）是同一种假恢复：`streamIsStale` 变 false
  // 只是因为**没有可比的时间戳**，本交易对这条推送根本还没到过。
  // 清除定时器挂在 ref 上、不进 effect cleanup：行情活跃时每一帧都会重跑本 effect，
  // cleanup 一 cancel 又不重排，播报就永远挂在屏上。
  const recoveredTimerRef = useRef<(() => void) | null>(null);
  useEffect(() => {
    if (streamIsStale) {
      wasStaleRef.current = true;
      return;
    }
    const timestampMs = streamLastEventAt ? Date.parse(streamLastEventAt) : Number.NaN;
    if (!wasStaleRef.current || !streamConnected || !Number.isFinite(timestampMs)) return;
    wasStaleRef.current = false;
    setRecoveredMessage(RECOVERED_MESSAGE);
    recoveredTimerRef.current?.();
    recoveredTimerRef.current = scheduler.scheduleTimeout(
      () => {
        recoveredTimerRef.current = null;
        setRecoveredMessage(null);
      },
      2_000,
      { pauseWhenHidden: false, pauseWhenGatewayOffline: false, runOnResume: true },
    );
  }, [scheduler, streamConnected, streamIsStale, streamLastEventAt]);
  useEffect(
    () => () => {
      recoveredTimerRef.current?.();
      recoveredTimerRef.current = null;
    },
    [],
  );

  return { chartStalledSeconds, recoveredMessage, streamDelaySeconds, streamIsStale };
}
