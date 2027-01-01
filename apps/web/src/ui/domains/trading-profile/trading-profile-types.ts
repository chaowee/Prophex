import { TRADING_RISK_DEFAULT_PCT, TRADING_RISK_MAX_PCT, TRADING_RISK_MIN_PCT } from "@/generated/gateway-contracts";

/**
 * 单笔风险的界。**与网关同源**：直接引用 `shared_constants.json` 自动生成的契约真源。
 */
export const TRADING_PROFILE_LIMITS = {
  risk_per_trade_percent: {
    min: TRADING_RISK_MIN_PCT,
    max: TRADING_RISK_MAX_PCT,
    step: 0.01,
    fallback: TRADING_RISK_DEFAULT_PCT,
    recommended: String(TRADING_RISK_DEFAULT_PCT),
  },
} as const;

/** 本次仓位的三态：空 = 不启用；合法 = 启用；非空但非法 = 挡住开始。 */
export type PositionCapitalState = "empty" | "valid" | "invalid";

/** 本次仓位的即时草稿：本金 + 单笔风险覆盖；两者都不写回设置。 */
export interface PositionGroup {
  accountCapital: string;
  setAccountCapital: (value: string) => void;
  /** 本次单笔风险（百分数），预填设置里的默认值；本次可改。 */
  riskPerTrade: string;
  /** 解析后的合法单笔风险数值（非法时为 null）。 */
  riskNumber: number | null;
  setRiskPerTrade: (value: string) => void;
  /** 设置里的默认风险（用于提示"默认 X%"）；读不到时是 5。 */
  defaultRisk: string;
  /** 默认值这次没读到（设置读取失败）；本次仍可用 5% 继续。 */
  riskDefaultMissing: boolean;
  state: PositionCapitalState;
  enabled: boolean;
  clear: () => void;
}
