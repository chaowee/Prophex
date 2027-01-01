import { useCallback, useEffect, useRef, useState } from "react";

import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";

interface UsePlanAlertArmingOptions {
  /** 当前方案是否允许设防（含报告、交易对、入场区间与可操作状态门控）。 */
  canArm: boolean;
  /** 当前方案所需提醒是否已全部设防。 */
  planArmed: boolean;
  /** 切换报告或方案时清空错误提示的重置键。 */
  resetKey?: string | null;
  /** 真正发起设防写入的异步执行体。 */
  executeArm: () => Promise<void>;
}

/**
 * 方案一键触价设防共享生命周期 Hook（整页票据与右栏投影共用）。
 * 内置卸载防护（`mountedRef`）与统一网关错误格式化，避免切报告或切页后写入已卸载组件状态。
 */
export function usePlanAlertArming({ canArm, planArmed, resetKey, executeArm }: UsePlanAlertArmingOptions) {
  const [arming, setArming] = useState(false);
  const [armError, setArmError] = useState<string | null>(null);
  const mountedRef = useRef(true);
  const executeArmRef = useRef(executeArm);

  useEffect(() => {
    executeArmRef.current = executeArm;
  }, [executeArm]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    setArmError(null);
  }, [resetKey]);

  const handleArm = useCallback(async () => {
    if (!canArm || arming || planArmed) return;
    setArming(true);
    setArmError(null);
    try {
      await executeArmRef.current();
    } catch (error) {
      if (mountedRef.current) {
        setArmError(formatErrorFact(gatewayErrorFact(error, "方案设防")));
      }
    } finally {
      if (mountedRef.current) {
        setArming(false);
      }
    }
  }, [arming, canArm, planArmed]);

  return { arming, armError, handleArm };
}
