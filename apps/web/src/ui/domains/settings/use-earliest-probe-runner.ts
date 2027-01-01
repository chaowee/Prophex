import { useCallback, useEffect, useRef, useState } from "react";

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { probeMarketDataEarliestKnown } from "./market-data-client";
import type { EarliestProbeBatch } from "./market-data-runtime-contract";

const IDLE_PROBE: EarliestProbeBatch = {
  symbol: null,
  total: 0,
  done: 0,
  missed: 0,
  running: false,
  abortedReason: null,
};

/**
 * 顺序重探上游起点：运行在行情数据运行时内，关闭弹窗不中止后台探测，
 * 仅在用户显式取消或运行时卸载时中止请求。
 */
export function useEarliestProbeRunner(onFinished: () => void) {
  const [batch, setBatch] = useState<EarliestProbeBatch>(IDLE_PROBE);
  const requestRef = useRef<AbortController | null>(null);
  const onFinishedRef = useRef(onFinished);
  onFinishedRef.current = onFinished;

  const abort = useCallback(() => {
    requestRef.current?.abort();
    requestRef.current = null;
  }, []);

  const cancel = useCallback(() => {
    abort();
    setBatch(IDLE_PROBE);
  }, [abort]);

  useEffect(() => abort, [abort]);

  const start = useCallback(async (symbol: string, timeframes: string[]) => {
    if (requestRef.current !== null) return;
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
        onFinishedRef.current();
      } else {
        setBatch((current) => (current.running ? { ...current, running: false } : current));
      }
    }
  }, []);

  return { batch, start, cancel };
}
