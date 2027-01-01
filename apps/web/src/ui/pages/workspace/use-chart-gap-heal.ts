import { useEffect, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import { usePollScheduler } from "@/ui/lib/use-polling";
import { loadMarketChart, type MarketChartResponse } from "@/ui/domains/workspace/market-client";
import { healRequest, type WindowCoverage } from "./chart-window-coverage";

/** 自愈重试之间的最短间隔：同一交易对/周期的同一段缺口若未缩减，按此间隔退避重试。 */
const HEAL_COOLDOWN_MS = 30_000;

type Options = {
  isActive?: boolean;
  symbol: string;
  timeframe: string;
  /** 屏上这一串点的对账结果（`chart-window-coverage`）：可补的那几段从这里读。 */
  coverage: WindowCoverage;
  /** 行情源是否处于不可用/降级：与缺口弹层的 `sourceUnavailable` 是同一个事实。 */
  sourceUnavailable?: boolean;
  /** 取回来的那一段交给调用方的**唯一合并入口**（守门与对账都在那里）。 */
  applySlice: (response: MarketChartResponse) => void;
};

/**
 * 断档自愈：屏上还有"网关说还会补"的缺口时，按那段缺口定向重取一次。
 *
 * 弹层说"待实时行情恢复后自动补齐"时，这里就**真的不发请求**——两处必须读同一个
 * `sourceUnavailable`，否则文案与行为会各说各话。恢复可用后清空退避、立即重跑。
 *
 * 退避按 `symbol:timeframe` 与当前缺口签名（`endTime|limit`）双键作用域：
 * - 切换交易对/周期互不阻塞；
 * - 长缺口补完一页后 `requestKey` 缩减，立即衔接到下一页；
 * - 上游暂不可用导致同一 `requestKey` 停留原地时，通过共享 `usePollScheduler` 挂 30s 退避；
 * - 非激活页签、页面隐藏或网关离线时自动暂停，避免无效后台补洞；
 * - 行情源由受阻恢复时，立刻清空退避重跑补洞。
 */
export function useChartGapHeal({
  isActive = true,
  symbol,
  timeframe,
  coverage,
  sourceUnavailable = false,
  applySlice,
}: Options): void {
  const scheduler = usePollScheduler();
  const cooldownsRef = useRef(new Map<string, { key: string; until: number }>());
  const prevUnavailableRef = useRef<boolean | undefined>(sourceUnavailable);
  const applySliceRef = useRef(applySlice);
  const [retryTick, setRetryTick] = useState(0);
  const request = healRequest(coverage);
  const requestKey = request ? `${request.endTime}|${request.limit}` : "";
  const requestEndTime = request?.endTime;
  const requestLimit = request?.limit;

  useEffect(() => {
    applySliceRef.current = applySlice;
  }, [applySlice]);

  useEffect(() => {
    const previous = prevUnavailableRef.current;
    prevUnavailableRef.current = sourceUnavailable;
    if (previous === true && !sourceUnavailable) {
      cooldownsRef.current.clear();
      setRetryTick((current) => current + 1);
    }
  }, [sourceUnavailable]);

  useEffect(() => {
    if (!isActive || sourceUnavailable) return;
    if (!symbol || requestEndTime === undefined || requestLimit === undefined) return;
    const scopeKey = `${symbol}:${timeframe}`;
    const existing = cooldownsRef.current.get(scopeKey);
    const now = Date.now();
    if (existing && existing.key === requestKey && now < existing.until) {
      return scheduler.scheduleTimeout(
        () => {
          setRetryTick((current) => current + 1);
        },
        existing.until - now,
        { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: true },
      );
    }
    const until = now + HEAL_COOLDOWN_MS;
    cooldownsRef.current.set(scopeKey, { key: requestKey, until });
    const cancelRetry = scheduler.scheduleTimeout(
      () => {
        setRetryTick((current) => current + 1);
      },
      HEAL_COOLDOWN_MS,
      { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: true },
    );
    const controller = new AbortController();
    void loadMarketChart(symbol, timeframe, {
      limit: requestLimit,
      endTime: requestEndTime,
      signal: controller.signal,
    })
      .then((response) => {
        if (!controller.signal.aborted) applySliceRef.current(response);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          logger.debug("chart gap heal failed", { symbol, timeframe, error: String(error) });
        }
      });
    return () => {
      cancelRetry();
      controller.abort();
    };
  }, [isActive, requestKey, requestEndTime, requestLimit, retryTick, scheduler, sourceUnavailable, symbol, timeframe]);
}
