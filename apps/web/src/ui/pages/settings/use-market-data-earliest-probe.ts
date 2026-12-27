import { useCallback, useEffect, useRef, useState } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { probeMarketDataEarliestKnown } from "@/ui/domains/settings/market-data-client";

/** 一次批量重探的进度与结果计数：`missed` 是**没问到**的键数（不是"上游没有更旧的"）。 */
export interface EarliestProbeBatch {
  symbol: string | null;
  total: number;
  done: number;
  missed: number;
  running: boolean;
  abortedReason?: string | null;
}

const IDLE: EarliestProbeBatch = { symbol: null, total: 0, done: 0, missed: 0, running: false, abortedReason: null };

/**
 * 「重探上游起点」的状态机：**逐个周期**问一次上游，一次批量跑一个交易对。
 *
 * 为什么是逐个问、不是一次问完一个交易对：网关那条端点一次只答一个 `(交易对, 周期)`
 * （一次 `limit=1` 的上游请求），批量由这里顺序发起——进度（N/M）与"没问到几个"因此是真的，
 * 而不是估算。别把它做成并发：上游请求要一个一个走那条代理腿。
 *
 * 中止（关掉浮层、组件卸载）只停循环，不写任何"完成了"的结论——那正是"没读到"与"没有"
 * 的区别；下一次开始会从零重新计数。
 */
export function useMarketDataEarliestProbe({ open, onFinished }: { open: boolean; onFinished: () => void }) {
  const [batch, setBatch] = useState<EarliestProbeBatch>(IDLE);
  const requestRef = useRef<AbortController | null>(null);
  // 回调每次都可能是新的引用（调用方多半写成行内箭头函数），所以放进 ref 里取最新的一份，
  // 免得把它列进 `start` 的依赖、让按钮的 onClick 每渲染一次就换一个身份。
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  const abort = useCallback(() => {
    requestRef.current?.abort();
    requestRef.current = null;
  }, []);

  const cancel = useCallback(() => {
    abort();
    setBatch(IDLE);
  }, [abort]);

  useEffect(() => {
    if (!open) cancel();
  }, [open, cancel]);

  useEffect(() => abort, [abort]);

  const start = useCallback(async (symbol: string, timeframes: string[]) => {
    if (requestRef.current !== null) return; // 一次只跑一个交易对
    const request = new AbortController();
    requestRef.current = request;
    const total = timeframes.length;
    let missed = 0;
    setBatch({ symbol, total, done: 0, missed: 0, running: true, abortedReason: null });
    try {
      for (const [index, timeframe] of timeframes.entries()) {
        try {
          const probe = await probeMarketDataEarliestKnown({ symbol, timeframe }, { signal: request.signal });
          if (!probe.probed) missed += 1;
        } catch (error) {
          if (request.signal.aborted) return;
          if (error instanceof GatewayRequestError && error.status === 503) {
            setBatch({
              symbol,
              total,
              done: index,
              missed: total - index,
              running: false,
              abortedReason: error.message,
            });
            break;
          }
          missed += 1;
          logger.warn("earliest-known probe failed", { symbol, timeframe, error });
        }
        setBatch({ symbol, total, done: index + 1, missed, running: true, abortedReason: null });
      }
    } finally {
      if (requestRef.current === request) {
        requestRef.current = null;
        setBatch((current) => ({ ...current, running: false }));
        // 边界可能刚被问早：覆盖读数要跟着重读，否则屏幕上还是旧的那一套。
        onFinishedRef.current();
      } else {
        setBatch((current) => (current.running ? { ...current, running: false } : current));
      }
    }
  }, []);

  return { batch, start, cancel };
}
