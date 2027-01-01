import { useCallback, useEffect, useRef, useState } from "react";

import { loadSettings } from "@/ui/domains/settings/settings-client";
import { useSettingsSnapshot } from "@/ui/domains/settings/settings-store";
import {
  TRADING_PROFILE_LIMITS,
  type PositionCapitalState,
  type PositionGroup,
} from "@/ui/domains/trading-profile/trading-profile-types";

const FALLBACK_RISK = String(TRADING_PROFILE_LIMITS.risk_per_trade_percent.fallback);
const STRICT_DECIMAL_PATTERN = /^\d+(?:\.\d+)?$/;

function sanitizeNumericInput(value: string): string {
  return value.replace(/[^\d.]/g, "");
}

function isStrictDecimal(value: string): boolean {
  return STRICT_DECIMAL_PATTERN.test(value);
}

function isValidRisk(value: string): boolean {
  const trimmed = value.trim();
  if (!isStrictDecimal(trimmed)) return false;
  const numeric = Number(trimmed);
  return Number.isFinite(numeric) && numeric > 0 && numeric <= 100;
}

/**
 * 本次「仓位计算」的即时草稿：本金 + 单笔风险。
 *
 * 两者都只属于这一次分析，不写回设置。单笔风险预填设置里的**默认值**；
 * 订阅响应式 `settings-store`，设置保存后直接应用新快照且不触发多余 GET。
 */
export function usePositionProfile(): { position: PositionGroup } {
  const snapshot = useSettingsSnapshot();
  const [accountCapital, setAccountCapital] = useState("");
  const [riskPerTrade, setRiskPerTrade] = useState(FALLBACK_RISK);
  const [defaultRisk, setDefaultRisk] = useState(FALLBACK_RISK);
  const [riskDefaultMissing, setRiskDefaultMissing] = useState(false);
  const riskTouched = useRef(false);

  const applyStoredRisk = useCallback((storedRaw: string | undefined) => {
    const stored = storedRaw?.trim() ?? "";
    if (isValidRisk(stored)) {
      setDefaultRisk(stored);
      if (!riskTouched.current) setRiskPerTrade(stored);
      setRiskDefaultMissing(false);
    } else {
      setDefaultRisk(FALLBACK_RISK);
      setRiskDefaultMissing(true);
    }
  }, []);

  useEffect(() => {
    if (snapshot) {
      applyStoredRisk(snapshot.trading_profile?.risk_per_trade_percent);
    }
  }, [applyStoredRisk, snapshot]);

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;

    const hydrate = async (initial: boolean) => {
      controller?.abort();
      controller = new AbortController();
      try {
        const settings = await loadSettings({ signal: controller.signal });
        if (active) applyStoredRisk(settings.trading_profile?.risk_per_trade_percent);
      } catch {
        if (active && initial) setRiskDefaultMissing(true);
      }
    };

    void hydrate(true);
    // 完整设置快照由 `settings-store` 同步（零多余 GET）；仅兼容不带 `trading_profile` 的片段事件时兜底重读。
    const onSettingsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ trading_profile?: unknown } | null>).detail;
      if (!detail || !("trading_profile" in detail)) {
        void hydrate(false);
      }
    };
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => {
      active = false;
      controller?.abort();
      window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
    };
  }, [applyStoredRisk]);

  const updateAccountCapital = useCallback((value: string) => {
    setAccountCapital(sanitizeNumericInput(value));
  }, []);

  const updateRisk = useCallback((value: string) => {
    const sanitized = sanitizeNumericInput(value);
    riskTouched.current = true;
    setRiskPerTrade(sanitized);
  }, []);

  const clear = useCallback(() => {
    setAccountCapital("");
    if (!isValidRisk(riskPerTrade)) {
      riskTouched.current = false;
      setRiskPerTrade(defaultRisk);
    }
  }, [defaultRisk, riskPerTrade]);

  const trimmed = accountCapital.trim();
  const numeric = Number(trimmed);
  const capitalValid = isStrictDecimal(trimmed) && Number.isFinite(numeric) && numeric > 0;
  const riskValid = isValidRisk(riskPerTrade);
  const riskNumber = riskValid ? Number(riskPerTrade.trim()) : null;
  const state: PositionCapitalState = !riskValid
    ? "invalid"
    : trimmed === ""
      ? "empty"
      : capitalValid
        ? "valid"
        : "invalid";

  return {
    position: {
      accountCapital,
      setAccountCapital: updateAccountCapital,
      riskPerTrade,
      riskNumber,
      setRiskPerTrade: updateRisk,
      defaultRisk,
      riskDefaultMissing,
      state,
      enabled: state === "valid",
      clear,
    },
  };
}
