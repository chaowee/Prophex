import type { MessageFact } from "./gateway-client";
import { isUpstreamRespondedFailure, type MarketEgressSnapshot } from "./market-diagnostics";
import { MARKET_UNAVAILABLE_NOTICE, PENDING_MARKET_NOTICE, UNCONFIRMED_MARKET_NOTICE } from "./market-notices";

/**
 * 「行情源怎么了」这**一个值**，以及它的措辞。
 *
 * 这件事散在几处各自算：主区那格压根没算（永远说「暂无自选交易对」），侧栏算一遍
 * （`gatewayConnected` + `runtimeAlert`），画布再算一遍（`isMarketSourceDown` 三个或项），
 * 于是同一刻两个出口能对同一件事给出相反的说法——最刺眼的一次是未开代理时侧栏说
 * 「正在读取自选列表…」、主区说「暂无自选交易对」。
 *
 * 三条判据：
 *
 * - **这是个值，不是一个布尔**。`unknown` 与 `ok` 必须分得开：`null` 是"本轮没有结论"，
 * 不是"在线"（AGENTS §2 的三态），而首帧永远是 `unknown`——那时说"不可用"是把没查当成查过了。
 * - **成因要带上**，因为处置完全不同：`auth` 是前端没拿到 token（重启 Prophex），`gateway` 是网关
 * 没起来，`market` 是够不到 Binance（未开代理就在这里），`symbol` 是这一个交易对这次没取到。
 * 前三者是全局的，`symbol` 的爆炸半径只有画布（列表与别的交易对照旧可用），所以它只由画布
 * 那一层作为输入传进来——类型上就看得出"别的层算不出这一档"。
 * - **口径与文案成对产出**：`card` 跟着状态一起交出来，消费方直接用它给的句子，不自己挑。
 * 这里不新写任何文案：等待/不可用两句取自 `market-notices.ts` 的单一来源，
 * 四档处置建议就在下面的表里。
 * - **`cached` 是单独一档**：`market_live=attention` 意味着 live 源本轮不可用、只剩本地快照。
 * 它不是 outage（不进告警），但中栏的连接门要求 live，所以这里产出 `degraded`——卡片与 `down`
 * 同形，右栏的报告/会话不受影响。
 */

type MarketSourceCause = "market" | "gateway" | "auth" | "symbol";

/** 等待卡：还没有结论。**不给重试**——本来就在等，摆一个按钮就是承诺一次没意义的重试。 */
interface MarketSourcePendingCard {
  title: string;
  detail: null;
  canRetry: false;
}

/** 未确认卡：问过了、这一轮没答上来。与等待卡同形，但要说出路。 */
interface MarketSourceUnconfirmedCard {
  title: string;
  detail: string;
  canRetry: true;
}

/** 故障卡：有结论了。`cause` 是诊断原文（只作为证据展示，不替代处置建议）。 */
interface MarketSourceFailureCard {
  title: string;
  detail: string;
  cause: string | null;
  /** 我方给的**可能性**（不是网关的结论）：接在诊断原文之后，写成"…时常见"，不写成归因。 */
  hint: string | null;
  canRetry: true;
}

export type MarketLiveStatus = "ok" | "attention" | "fail" | null;

export type MarketSourceState =
  | { kind: "unknown"; card: MarketSourcePendingCard }
  | { kind: "unconfirmed"; card: MarketSourceUnconfirmedCard }
  | { kind: "ok"; card: null }
  // `cached` 档：live 源本轮不可用、只剩本地快照。不是 outage，但中栏不放图。
  | { kind: "degraded"; card: MarketSourceFailureCard }
  | { kind: "down"; cause: MarketSourceCause; detail: string | null; card: MarketSourceFailureCard };

interface MarketSourceInputs {
  /** 网关这一侧的失败结论：`null` = 这一侧没有结论（不是"离线"）。 */
  gatewayDown: "auth" | "unreachable" | null;
  /** 诊断摘要的结论：`null` = 本轮没有诊断结论。 */
  marketUnavailable: boolean | null;
  /** 诊断里 `market_live` 那条检查的原文。 */
  marketUnavailableDetail?: string | null;
  /** `market_live` 的完整结论：`attention` = 只剩快照；中栏的严格 live 门据此关掉缓存图。 */
  marketLiveStatus?: MarketLiveStatus;
  /** 网关实测的系统代理出口快照（直连 vs 系统代理）。 */
  marketEgress?: MarketEgressSnapshot | null;
  /** **这一轮**诊断请求失败了（与"还没问"必须分开：前者要说出路，后者本来就在等）。 */
  diagnosticsFailed?: boolean;
  /** 只有画布那一层拿得到：**该交易对这一次**请求失败（爆炸半径是画布）。 */
  /** 只作"这个交易对这一次失败了"的存在性判据；句子由本模块自己的卡片文案给。 */
  symbolError?: MessageFact | null;
}

/**
 * 四档成因各自的处置建议。
 *
 * `Record<MarketSourceCause, string>` 而不是可选字段：加一档成因却忘了给建议，编译就不过——
 * 与侧栏那张「五档一一对齐」的措辞表同一个理由。
 */
const MARKET_SOURCE_ADVICE: Record<MarketSourceCause, string> = {
  market: `${MARKET_UNAVAILABLE_NOTICE.title}。${MARKET_UNAVAILABLE_NOTICE.detail}`,
  gateway: "网关暂不可达。请检查网关是否在运行后重试。",
  // 网关是活的，只是不接受这个请求的 token：处置办法是重启 Prophex（启动时会注入 token），
  // 而不是去查网络。混成"网关不可用"会把排查方向带偏。
  auth: "本地 token 不被网关接受。请重新启动 Prophex（启动时会注入本地 token）。",
  symbol: "当前交易对的行情暂不可用。请重试连接。",
};

/**
 * 每一档成因后面那句"**常见**原因"。
 *
 * 只给 `market`：够不到 Binance 时最常见的原因就是本机出不去（没开代理/VPN），把这句摆在证据旁边
 * 才省掉一轮猜测。措辞守 AGENTS §2：写"…不通时常见"是**可能性**，写"因为代理没开"是断言——
 * 应用没法证明本机代理的状态（网关只会报 `request_timeout`，那件事与代理之间是相关不是因果）。
 * 其余三档不给：`auth`/`gateway`/`symbol` 的处置建议已经点明了各自该查什么。
 */
const MARKET_SOURCE_CAUSE_HINT: Record<MarketSourceCause, string | null> = {
  market: "网络或代理（VPN/CLASH）不通时常见",
  gateway: null,
  auth: null,
  symbol: null,
};

function resolveMarketCauseHint(
  cause: MarketSourceCause,
  detail: string | null,
  marketEgress: MarketEgressSnapshot | null | undefined,
): string | null {
  if (cause !== "market") return MARKET_SOURCE_CAUSE_HINT[cause];
  if (isUpstreamRespondedFailure(detail)) return null;
  if (marketEgress?.mode === "direct") {
    return "当前未检测到系统代理，请开启 Clash / VPN 系统代理";
  }
  if (marketEgress?.mode === "proxy") {
    return "已走系统代理但未能连通，请检查 Clash 运行状态或切换节点";
  }
  return MARKET_SOURCE_CAUSE_HINT.market;
}

function failureCard(
  cause: MarketSourceCause,
  detail: string | null,
  marketEgress?: MarketEgressSnapshot | null,
): MarketSourceFailureCard {
  const hint = resolveMarketCauseHint(cause, detail, marketEgress);
  return {
    title: MARKET_UNAVAILABLE_NOTICE.title,
    detail: MARKET_SOURCE_ADVICE[cause],
    cause: detail,
    hint,
    canRetry: true,
  };
}

/**
 * `cached` 档的卡片：与 `down` 同形，但不给"网络/代理"那句可能性——它是快照过期，不是一次
 * 刚发生的探测失败；处置建议与 market 档同一句。
 */
const DEGRADED_CARD: MarketSourceFailureCard = {
  title: MARKET_UNAVAILABLE_NOTICE.title,
  detail: MARKET_SOURCE_ADVICE.market,
  cause: null,
  hint: null,
  canRetry: true,
};

export function resolveMarketSourceState(inputs: MarketSourceInputs): MarketSourceState {
  const {
    gatewayDown,
    marketUnavailable,
    marketUnavailableDetail = null,
    marketLiveStatus = null,
    marketEgress = null,
    diagnosticsFailed = false,
    symbolError = null,
  } = inputs;

  // 成因按优先级排序：auth > gateway > market > symbol。
  // 前三档互相排斥（各有各的结论来源），`symbol` 是"别的都没有结论、而这一个交易对失败了"。
  if (gatewayDown !== null) {
    return gatewayDown === "auth"
      ? { kind: "down", cause: "auth", detail: null, card: failureCard("auth", null) }
      : { kind: "down", cause: "gateway", detail: null, card: failureCard("gateway", null) };
  }
  if (marketUnavailable === true) {
    return {
      kind: "down",
      cause: "market",
      detail: marketUnavailableDetail,
      card: failureCard("market", marketUnavailableDetail, marketEgress),
    };
  }
  // 全局只剩快照：比单标的失败更宽，但不压过真正的 fail。中栏的连接门据此关掉缓存图。
  if (marketLiveStatus === "attention") {
    return { kind: "degraded", card: DEGRADED_CARD };
  }
  if (symbolError !== null) {
    return { kind: "down", cause: "symbol", detail: null, card: failureCard("symbol", null) };
  }
  if (marketUnavailable === null) {
    // "还没问"与"问了没答上来"是两件事：前者本来就在等，后者要有出路。
    return diagnosticsFailed
      ? {
          kind: "unconfirmed",
          card: { title: UNCONFIRMED_MARKET_NOTICE.title, detail: UNCONFIRMED_MARKET_NOTICE.detail, canRetry: true },
        }
      : {
          kind: "unknown",
          card: { title: PENDING_MARKET_NOTICE.title, detail: null, canRetry: false },
        };
  }
  return { kind: "ok", card: null };
}
