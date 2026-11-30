/**
 * 交易偏好只剩**单笔风险的默认值**：判断侧三项（设置类型 / 入场触发 / 背离处置）
 * 只进提示词、不参与任何确定性判断，已从设置与界面退役。
 */
export interface TradingProfileResponse {
  risk_per_trade_percent: string;
}

/**
 * 单笔风险的界。**与网关同源**：`TradingProfileSettings` 的校验器要求 `(0, 100]`。
 * 界面允许提交的区间必须是后端接受区间的子集；空串/越界值在失焦与保存时夹取。
 */
export const TRADING_PROFILE_LIMITS = {
  risk_per_trade_percent: {
    min: 0.1,
    max: 100,
    step: 0.1,
    fallback: 5,
    recommended: "5",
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
