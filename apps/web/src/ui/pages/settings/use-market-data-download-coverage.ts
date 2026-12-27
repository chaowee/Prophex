import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { loadMarketDataCoverage, type MarketDataCoverageResponse } from "@/ui/domains/settings/market-data-client";

export function useMarketDataDownloadCoverage({
  onCoverageChange,
}: {
  onCoverageChange?: (coverage: MarketDataCoverageResponse[] | null) => void;
}) {
  const [coverage, setCoverage] = useState<MarketDataCoverageResponse[] | null>(null);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [coverageError, setCoverageError] = useState<ErrorFact | null>(null);
  const coverageRequestRef = useRef<AbortController | null>(null);
  const onCoverageChangeRef = useRef(onCoverageChange);
  onCoverageChangeRef.current = onCoverageChange;

  const check = useCallback(async () => {
    coverageRequestRef.current?.abort();
    const request = new AbortController();
    coverageRequestRef.current = request;
    setCoverageLoading(true);
    setCoverageError(null);
    try {
      const items = await loadMarketDataCoverage({ signal: request.signal });
      if (coverageRequestRef.current !== request) return;
      setCoverage(items);
      onCoverageChangeRef.current?.(items);
    } catch (error) {
      if (coverageRequestRef.current !== request) return;
      setCoverageError(gatewayErrorFact(error, "行情数据覆盖情况"));
    } finally {
      if (coverageRequestRef.current === request) {
        coverageRequestRef.current = null;
        setCoverageLoading(false);
      }
    }
  }, []);

  useEffect(
    () => () => {
      coverageRequestRef.current?.abort();
      coverageRequestRef.current = null;
    },
    [],
  );

  return { coverage, setCoverage, coverageLoading, coverageError, check };
}
