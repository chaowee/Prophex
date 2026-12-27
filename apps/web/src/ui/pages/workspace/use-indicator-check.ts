import { useCallback, useEffect, useRef, useState } from "react";
import type { IndicatorId, IndicatorMode, IndicatorPresetId } from "@/generated/gateway-contracts";
import { tWarn } from "@/ui/lib/i18n/ui-language";
import { createLogger } from "@/ui/lib/logger";
import { loadDebugIndicators } from "@/ui/domains/workspace/debug-client";
import type { DebugIndicatorsResponse } from "@/generated/gateway-response-contracts";

const logger = createLogger("indicator-check");

/** 裸 404（网关未挂载该路由）时的提示文案。 */
export const CHECK_NOT_ENABLED_COPY = "指标检查不可用：这台网关没有这条接口。";

export interface IndicatorCheckState {
  data: DebugIndicatorsResponse | null;
  isLoading: boolean;
  error: string | null;
  /** 当前错误是否可通过重试恢复：路由缺席不可重试，数据未就绪或瞬时故障可重试。 */
  errorRetryable: boolean;
  retry: () => void;
}

/**
 * 「技术输入 → 数据核对」页签的取数状态。
 * 页签未激活时不发起请求；切换标的或周期时立即清空旧结果，避免表头残留上一标的读数。
 */
export function useIndicatorCheck(
  symbol: string,
  timeframe: string,
  enabled = true,
  indicatorMode: IndicatorMode = "preset",
  specs?: ReadonlyArray<{ type: IndicatorId; params: readonly number[] }>,
  indicatorPreset: IndicatorPresetId = "balanced",
): IndicatorCheckState {
  const [data, setData] = useState<DebugIndicatorsResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorRetryable, setErrorRetryable] = useState(false);
  const activeControllerRef = useRef<AbortController | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      if (!enabled) return;
      setIsLoading(true);
      setError(null);
      setErrorRetryable(false);
      try {
        const result = await loadDebugIndicators(symbol, timeframe, undefined, {
          signal,
          mode: indicatorMode,
          preset: indicatorPreset,
          specs: indicatorMode === "custom" ? specs : undefined,
        });
        if (signal?.aborted) return;
        if (result.kind === "missing") {
          setData(null);
          setError(CHECK_NOT_ENABLED_COPY);
          return;
        }
        if (result.kind === "unavailable") {
          setData(null);
          setError(result.message);
          setErrorRetryable(true);
          return;
        }
        setData(result.data);
      } catch (err) {
        if (!signal?.aborted) {
          logger.warn("indicator check load failed", { error: String(err) });
          setError(tWarn("加载指标检查数据失败"));
          setErrorRetryable(true);
        }
      } finally {
        if (!signal?.aborted) setIsLoading(false);
      }
    },
    [symbol, timeframe, enabled, indicatorMode, indicatorPreset, specs],
  );

  const retry = useCallback(() => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;
    void load(controller.signal);
  }, [load]);

  useEffect(() => {
    if (!enabled) {
      activeControllerRef.current?.abort();
      activeControllerRef.current = null;
      setData(null);
      setError(null);
      setIsLoading(false);
      return;
    }
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;
    void load(controller.signal);
    return () => {
      controller.abort();
      if (activeControllerRef.current === controller) activeControllerRef.current = null;
    };
  }, [enabled, load]);

  useEffect(() => {
    setData(null);
    setError(null);
  }, [symbol, timeframe, indicatorMode, indicatorPreset, specs]);

  return { data, isLoading, error, errorRetryable, retry };
}
