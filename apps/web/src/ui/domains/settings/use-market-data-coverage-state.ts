import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { loadMarketDataCoverage, type MarketDataCoverageResponse } from "./market-data-client";

/** 全站单一本地行情覆盖快照读取器：保留上一份成功覆盖读数，新请求自动中止旧请求。 */
export function useMarketDataCoverageState({ clearOnEmpty }: { clearOnEmpty?: boolean }) {
  const [coverage, setCoverage] = useState<MarketDataCoverageResponse[] | null>(null);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [coverageError, setCoverageError] = useState<ErrorFact | null>(null);
  const requestRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (clearOnEmpty) {
      requestRef.current?.abort();
      requestRef.current = null;
      setCoverage(null);
      setCoverageError(null);
      setCoverageLoading(false);
    }
  }, [clearOnEmpty]);

  useEffect(
    () => () => {
      requestRef.current?.abort();
      requestRef.current = null;
    },
    [],
  );

  const refreshCoverage = useCallback(async () => {
    requestRef.current?.abort();
    const request = new AbortController();
    requestRef.current = request;
    setCoverageLoading(true);
    setCoverageError(null);
    try {
      const items = await loadMarketDataCoverage({ signal: request.signal });
      if (requestRef.current !== request) return;
      setCoverage(items);
    } catch (error: unknown) {
      if (request.signal.aborted || requestRef.current !== request) return;
      setCoverageError(gatewayErrorFact(error, "行情数据覆盖情况"));
      logger.warn("market data coverage check failed", { error: String(error) });
    } finally {
      if (requestRef.current === request) {
        requestRef.current = null;
        setCoverageLoading(false);
      }
    }
  }, []);

  return { coverage, coverageLoading, coverageError, refreshCoverage };
}
