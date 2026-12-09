import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

/** 四状态的中文/英文标签。未登记的值**原样透出**——不编翻译（与 presentation.ts 同一条纪律）。 */
const STATE_LABELS: Record<string, Record<OutputLanguage, string>> = {
  // 拥挤 crowding_state
  crowded_longs: { "zh-CN": "多头拥挤", "en-US": "Crowded longs" },
  crowded_shorts: { "zh-CN": "空头拥挤", "en-US": "Crowded shorts" },
  balanced: { "zh-CN": "常态", "en-US": "Balanced" },
  // 持仓 positioning_state
  public_long: { "zh-CN": "散户偏多", "en-US": "Public long" },
  public_short: { "zh-CN": "散户偏空", "en-US": "Public short" },
  top_trader_long: { "zh-CN": "大户偏多", "en-US": "Top traders long" },
  top_trader_short: { "zh-CN": "大户偏空", "en-US": "Top traders short" },
  divergent: { "zh-CN": "多空分歧", "en-US": "Divergent" },
  // 杠杆 leverage_regime
  long_buildup: { "zh-CN": "多头建仓", "en-US": "Long buildup" },
  short_buildup: { "zh-CN": "空头建仓", "en-US": "Short buildup" },
  short_covering: { "zh-CN": "空头回补", "en-US": "Short covering" },
  long_liquidation: { "zh-CN": "多头去杠杆", "en-US": "Long liquidation" },
  mixed: { "zh-CN": "窗口分歧", "en-US": "Mixed" },
  // 资金流 flow_state
  aggressive_buying: { "zh-CN": "买盘占优", "en-US": "Aggressive buying" },
  aggressive_selling: { "zh-CN": "卖盘占优", "en-US": "Aggressive selling" },
  unknown: { "zh-CN": "未判定", "en-US": "Undetermined" },
};

const SPOT_PERP_FLOW_LABELS: Record<string, Record<OutputLanguage, string>> = {
  spot_leading_buy: { "zh-CN": "现货领买", "en-US": "Spot-led buying" },
  spot_leading_sell: { "zh-CN": "现货领卖", "en-US": "Spot-led selling" },
  perp_leverage_buy: { "zh-CN": "合约虚火追多", "en-US": "Perp-led buying" },
  perp_leverage_sell: { "zh-CN": "合约单边砸盘", "en-US": "Perp-led selling" },
  aligned_buy: { "zh-CN": "期现共振买入", "en-US": "Aligned buying" },
  aligned_sell: { "zh-CN": "期现共振卖出", "en-US": "Aligned selling" },
  balanced: { "zh-CN": "期现均衡", "en-US": "Balanced" },
  unavailable: { "zh-CN": "不可用", "en-US": "Unavailable" },
};

const STATE_KIND_LABELS: Record<OutputLanguage, Record<string, string>> = {
  "zh-CN": {
    crowding_state: "拥挤",
    positioning_state: "持仓",
    leverage_regime: "杠杆",
    flow_state: "资金流",
  },
  "en-US": {
    crowding_state: "Crowding",
    positioning_state: "Positioning",
    leverage_regime: "Leverage",
    flow_state: "Flow",
  },
};

function languageOf(language: OutputLanguage | string): OutputLanguage {
  return normalizeOutputLanguage(language);
}

export function formatSentimentStateValue(
  _kind: keyof (typeof STATE_KIND_LABELS)["zh-CN"],
  value: string | undefined,
  language: OutputLanguage | string,
): string {
  const lang = languageOf(language);
  const raw = value ?? "unknown";
  return STATE_LABELS[raw]?.[lang] ?? raw;
}

export function formatSentimentStateKind(
  kind: keyof (typeof STATE_KIND_LABELS)["zh-CN"],
  language: OutputLanguage | string,
): string {
  return STATE_KIND_LABELS[languageOf(language)][kind] ?? kind;
}

/** 四状态的类别序（拥挤 / 持仓 / 杠杆 / 资金流）：背景卡的四枚小格按它排。 */
export const SENTIMENT_STATE_KINDS = ["crowding_state", "positioning_state", "leverage_regime", "flow_state"] as const;

export function formatSpotPerpFlowState(value: string | null | undefined, language: OutputLanguage | string): string {
  const lang = languageOf(language);
  const raw = value ?? "unavailable";
  return SPOT_PERP_FLOW_LABELS[raw]?.[lang] ?? raw;
}
