import { useCallback, useEffect, useRef, useState } from "react";

import { loadSettings } from "@/ui/domains/settings/settings-client";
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
 * 默认值读不到时用 5% 继续，并如实标注"默认值没读到"——不因为一个设置读取失败挡住分析。
 * 本金为空即不启用仓位；非空但本金或风险非法则挡住开始。
 */
export function usePositionProfile(): { position: PositionGroup } {
  const [accountCapital, setAccountCapital] = useState("");
  const [riskPerTrade, setRiskPerTrade] = useState(FALLBACK_RISK);
  const [defaultRisk, setDefaultRisk] = useState(FALLBACK_RISK);
  const [riskDefaultMissing, setRiskDefaultMissing] = useState(false);
  const riskTouched = useRef(false);

  useEffect(() => {
    let active = true;
    let controller: AbortController | null = null;

    const hydrate = async (initial: boolean) => {
      controller?.abort();
      controller = new AbortController();
      try {
        const settings = await loadSettings({ signal: controller.signal });
        if (!active) return;
        const stored = settings.trading_profile?.risk_per_trade_percent?.trim() ?? "";
        if (isValidRisk(stored)) {
          setDefaultRisk(stored);
          if (!riskTouched.current) setRiskPerTrade(stored);
          setRiskDefaultMissing(false);
        } else {
          setDefaultRisk(FALLBACK_RISK);
          setRiskDefaultMissing(true);
        }
      } catch {
        // 首次读失败如实标注默认值没读到；设置页保存后的重读失败保留上一次成功值，
        // 不拿一次网络抖动把用户看到的默认风险改成"没读到"。
        if (active && initial) setRiskDefaultMissing(true);
      }
    };

    void hydrate(true);
    const onSettingsUpdated = () => void hydrate(false);
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => {
      active = false;
      controller?.abort();
      window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
    };
  }, []);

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
