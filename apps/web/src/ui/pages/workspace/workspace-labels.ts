import type { MarketDataSource, MarketLevelKind, StatusCode } from "@/generated/gateway-contracts";
import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { actionableMarketBlockFact } from "@/ui/lib/market-diagnostics";
import { MARKET_UNAVAILABLE_NOTICE } from "@/ui/lib/market-notices";
import { hasChineseText } from "@/ui/lib/presentation";

/** 行情来源的界面名：`MarketDataSource` 三个值的唯一说法；不认识的来源怎么显示由各面板自己决定。 */
export const MARKET_DATA_SOURCE_LABELS: Record<MarketDataSource, string> = {
  // 值是 zh 键；渲染点统一 tWarn（词典给英文面）。
  live: "实时",
  cached: "本地快照",
  unavailable: "不可用",
};

/** 客观技术事实面板的筹码位显示名。 */
export const MARKET_LEVEL_LABELS: Record<MarketLevelKind, string> = {
  poc: "POC",
  vah: "价值区上沿",
  val: "价值区下沿",
};

/** 报告列表读取失败的标题：右栏空态与历史引用弹窗共用一份。 */
export const REPORT_LIST_FAILED_TITLE = "报告列表加载失败";

const MARKET_STATUS_LABELS = {
  live: "实时行情已连接。",
  cached: "行情源不可用。",
  unavailable: `${MARKET_UNAVAILABLE_NOTICE.title}。${MARKET_UNAVAILABLE_NOTICE.detail}`,
  network: "实时行情连接异常，请稍后重试。",
  timeout: "实时行情请求超时，请稍后重试。",
} as const;

/**
 * 状态码/网关原话 → 错误事实。规则只有这一份：字符串面（渲染时组装）与事实面（存进槽位）
 * 两种用法都从这里来，避免"两处各判一遍、漂一处"。
 *
 * 返回 `null` 表示"没有可说的"；返回字符串表示网关原话（它不是词典键，按内容直接上屏）。
 */
function marketStatusFact(
  message: string | null | undefined,
  statusCode?: StatusCode | null,
): ErrorFact | string | null {
  if (statusCode === "market_live") return { kind: "key", zh: MARKET_STATUS_LABELS.live };
  if (statusCode === "market_cached") return { kind: "key", zh: MARKET_STATUS_LABELS.cached };
  if (statusCode === "market_unavailable") return { kind: "key", zh: MARKET_STATUS_LABELS.unavailable };
  const blockFact = actionableMarketBlockFact(message);
  if (blockFact !== null) return blockFact;
  if (!message || hasChineseText(message)) return message ?? null;

  const normalized = message.trim().toLowerCase();
  if (normalized.includes("timeout")) return { kind: "key", zh: MARKET_STATUS_LABELS.timeout };
  if (normalized.includes("network") || normalized.includes("probe")) {
    return { kind: "key", zh: MARKET_STATUS_LABELS.network };
  }
  if (normalized.includes("unavailable")) return { kind: "key", zh: MARKET_STATUS_LABELS.unavailable };
  if (normalized.includes("live") && normalized.includes("fresh")) {
    return { kind: "key", zh: MARKET_STATUS_LABELS.live };
  }
  return message;
}

/** 字符串面：渲染点直接取句子（内部与事实面共用同一张规则表）。 */
export function formatMarketStatusMessage(message: string | null | undefined, statusCode?: StatusCode | null) {
  const fact = marketStatusFact(message, statusCode);
  return fact === null ? null : formatErrorFact(fact);
}
