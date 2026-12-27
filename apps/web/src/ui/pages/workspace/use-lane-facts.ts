import { useCallback, useEffect, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { loadLaneFacts, type LaneFacts, type LaneFactsCollection } from "@/ui/domains/workspace/facts-client";

/**
 * 客观背景读数：一组周期的 `/facts`（识别页的三档泳道、技术输入的主周期 + 参考周期共用）。
 *
 * `enabled` 为 false 时不取数（技术输入只有打开「客观背景」页签才问）；
 * 依赖按内容而不是数组身份：调用方每次渲染新建数组时，按身份做依赖会反复取数并自我触发。
 * 新的一次读数开始就清空旧读数——否则换标的时上一个币的 as-of 会顶着"正在读取"显示。
 */
export function useLaneFacts(options: {
  symbol: string;
  timeframes: readonly string[];
  enabled?: boolean;
}): LaneFactsCollection {
  const { symbol, timeframes, enabled = true } = options;
  const timeframeKey = timeframes.join("|");
  const [lanes, setLanes] = useState<ReadonlyMap<string, LaneFacts>>(() => new Map());
  const [unavailable, setUnavailable] = useState<readonly string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ErrorFact | null>(null);
  const [revision, setRevision] = useState(0);
  const retry = useCallback(() => setRevision((current) => current + 1), []);

  useEffect(() => {
    const requested = timeframeKey ? timeframeKey.split("|") : [];
    if (!enabled || !symbol || requested.length === 0) {
      setLanes(new Map());
      setUnavailable([]);
      setError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setLanes(new Map());
    setUnavailable([]);
    void loadLaneFacts({ symbol, timeframes: requested, signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        setLanes(result.lanes);
        setUnavailable(result.unavailable);
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return;
        setLanes(new Map());
        setUnavailable([]);
        setError(gatewayErrorFact(cause, "客观背景"));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [enabled, revision, symbol, timeframeKey]);

  return { lanes, unavailable, loading, error, retry };
}
