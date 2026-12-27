import type { OutputLanguage } from "@/generated/gateway-contracts";
import type { ErrorFact } from "./gateway-client";
import { currentUiLanguage, translate } from "./i18n/ui-language";

/**
 * Binance 地区合规封锁（HTTP 451）与节点访问拒绝（HTTP 403）的单一文案真源。
 *
 * 与超时/断网不同，这两类响应证明本机代理链路已连通上游，但当前代理出口所在地区或 IP
 * 被 Binance 服务端拒绝——继续原地等待不会自愈，处置动作只能是切换代理节点地区。
 */
export const MARKET_REGION_RESTRICTED_NOTICE =
  "当前网络出口地区受 Binance 限制（HTTP 451）；美/加/英/荷/新/港/日出口常受限制，建议切至台湾或非受限欧洲节点后重试";

export const MARKET_ACCESS_FORBIDDEN_NOTICE = "当前网络出口被 Binance 拒绝访问（HTTP 403），请更换代理节点后重试";

function isRegionRestrictedReason(raw: string): boolean {
  return (
    raw === "http_451" || raw === "Binance region restricted (HTTP 451)" || raw === MARKET_REGION_RESTRICTED_NOTICE
  );
}

function isAccessForbiddenReason(raw: string): boolean {
  return raw === "http_403" || raw === "Binance access forbidden (HTTP 403)" || raw === MARKET_ACCESS_FORBIDDEN_NOTICE;
}

/**
 * 识别需要用户主动切换代理出口的明确上游拦截（HTTP 451 / 403）。
 *
 * 画布已有本地缓存 K 线时，常规断连只展示低打扰的「行情源不可用」兜底；但地区封锁或出口拒绝
 * 不会随时间自愈，必须以明确动作指引上浮到工作台通知条主槽位。
 */
export function actionableMarketBlockFact(detail: string | null | undefined): ErrorFact | null {
  const raw = String(detail ?? "").trim();
  if (!raw) return null;
  if (isRegionRestrictedReason(raw)) return { kind: "key", zh: MARKET_REGION_RESTRICTED_NOTICE };
  if (isAccessForbiddenReason(raw)) return { kind: "key", zh: MARKET_ACCESS_FORBIDDEN_NOTICE };
  return null;
}

/**
 * 判断失败原因是否来自 Binance 已经返回的 HTTP 响应（而非网络/代理链路不通）。
 *
 * 上游已应答（451 地区受限 / 403 拒绝 / 418·429 限流 / 5xx 上游故障）时，不能再附加
 * 「网络或代理不通时常见」的可能性提示，否则会与真实故障成因自相矛盾。
 */
export function isUpstreamRespondedFailure(detail: string | null | undefined): boolean {
  const raw = String(detail ?? "").trim();
  if (!raw) return false;
  if (isRegionRestrictedReason(raw) || isAccessForbiddenReason(raw)) return true;
  if (/^http_(418|429|5\d\d)$/.test(raw)) return true;
  if (/^Binance upstream error \(HTTP 5\d\d\)$/.test(raw)) return true;
  if (/^binance[ _]rate[ _]limited/i.test(raw)) return true;
  return false;
}

function translateMarketDiagnosticReason(reason: string, language: OutputLanguage = currentUiLanguage()): string {
  if (reason === "refresh pending") return translate("等待刷新", language);
  if (reason === "Binance snapshot unavailable") return translate("行情快照不可用", language);
  if (reason === "Binance live probe network_error" || reason === "network_error") {
    return translate("行情探测网络错误", language);
  }
  if (reason === "Binance live probe request_timeout" || reason === "request_timeout") {
    return translate("行情探测请求超时", language);
  }
  if (reason === "Binance live probe proxy_error" || reason === "proxy_error") {
    return translate("行情探测代理错误", language);
  }
  if (reason === "local_rate_budget_exhausted") {
    return translate("本机请求配额已耗尽，请稍后重试", language);
  }
  if (isRegionRestrictedReason(reason)) {
    return translate(MARKET_REGION_RESTRICTED_NOTICE, language);
  }
  if (isAccessForbiddenReason(reason)) {
    return translate(MARKET_ACCESS_FORBIDDEN_NOTICE, language);
  }
  const rateLimited =
    /^binance_rate_limited_retry_after_(\d+)s$/.exec(reason) ??
    /^binance rate limited retry after (\d+)s$/.exec(reason);
  if (rateLimited) {
    return translate("行情限流，{seconds} 秒后重试", language, { seconds: rateLimited[1] ?? "" });
  }
  const httpRateLimit = /^http_(418|429)$/.exec(reason);
  if (httpRateLimit) {
    return translate("行情限流（HTTP {code}）", language, { code: httpRateLimit[1] ?? "" });
  }
  const httpServerError = /^Binance upstream error \(HTTP (5\d\d)\)$/.exec(reason) ?? /^http_(5\d\d)$/.exec(reason);
  if (httpServerError) {
    return translate("Binance 上游服务响应不可用（HTTP {code}）", language, { code: httpServerError[1] ?? "" });
  }
  return reason;
}

/**
 * 市场诊断原文（`DiagnosticCheck.detail`）的双语展示映射。
 *
 * 网关 `readiness_detail()` 与 `localized_refresh_reason()` 返回稳定的英文结构化短语，
 * 前端在此处统一翻成面向用户的界面文案；未登记的新增短语保持原样透出，不静默吞成泛化文案。
 */
export function formatMarketDiagnosticDetail(
  detail: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  const raw = String(detail ?? "").trim();
  if (!raw) return null;
  if (raw === "fresh live stream ticker") return translate("实时流正常", language);
  if (raw === "unavailable") return translate("不可用", language);
  if (raw === "Binance live client is unavailable") return translate("行情客户端不可用", language);

  const freshLive = /^fresh live \(last_success_at=(.+)\)$/.exec(raw);
  if (freshLive) {
    return translate("实时行情（最近成功：{time}）", language, { time: freshLive[1] ?? "" });
  }

  const cachedSnapshot = /^cached snapshot \(last_success_at=(.+?); (.+)\)$/.exec(raw);
  if (cachedSnapshot) {
    const reason = translateMarketDiagnosticReason(cachedSnapshot[2] ?? "", language);
    return translate("最近快照（最近成功：{time}；{reason}）", language, {
      time: cachedSnapshot[1] ?? "",
      reason,
    });
  }

  return translateMarketDiagnosticReason(raw, language);
}

export interface MarketEgressSnapshot {
  mode: "direct" | "proxy";
  proxy_url?: string | null;
}

interface MarketDiagnosticCauseSummary {
  shortLabel: string;
  tooltip: string;
  egressLabel: string | null;
  headline: string;
  guidance: string;
  analysisHint: string;
}

function formatMarketEgressLabel(
  egress: MarketEgressSnapshot | null | undefined,
  language: OutputLanguage,
): string | null {
  if (!egress) return null;
  if (egress.mode === "direct") {
    return translate("直连（未检测到系统代理）", language);
  }
  return egress.proxy_url
    ? translate("系统代理 {proxy}", language, { proxy: egress.proxy_url })
    : translate("系统代理", language);
}

interface CauseContext {
  reason: string;
  language: OutputLanguage;
  egressLabel: string | null;
}

function isProxyErrorReason(reason: string): boolean {
  return reason === "Binance live probe proxy_error" || reason === "proxy_error" || reason === "行情探测代理错误";
}

function isTimeoutReason(reason: string): boolean {
  return (
    reason === "Binance live probe request_timeout" || reason === "request_timeout" || reason === "行情探测请求超时"
  );
}

function isNetworkErrorReason(reason: string): boolean {
  return reason === "Binance live probe network_error" || reason === "network_error" || reason === "行情探测网络错误";
}

function parseRateLimitedSeconds(reason: string): string | null {
  const match =
    /^binance_rate_limited_retry_after_(\d+)s$/.exec(reason) ??
    /^binance rate limited retry after (\d+)s$/.exec(reason);
  return match ? (match[1] ?? "") : null;
}

function parseHttpServerErrorCode(reason: string): string | null {
  const match = /^Binance upstream error \(HTTP (5\d\d)\)$/.exec(reason) ?? /^http_(5\d\d)$/.exec(reason);
  return match ? (match[1] ?? "") : null;
}

function extractDiagnosticReason(raw: string): string {
  const cachedSnapshot = /^cached snapshot \(last_success_at=.+?; (.+)\)$/.exec(raw);
  return (cachedSnapshot ? (cachedSnapshot[1] ?? "") : raw).trim();
}

function buildRegionRestrictedCause({ language, egressLabel }: CauseContext): MarketDiagnosticCauseSummary {
  return {
    shortLabel: translate("出口地区受限 (HTTP 451)", language),
    tooltip: translate(MARKET_REGION_RESTRICTED_NOTICE, language),
    egressLabel,
    headline: translate("当前出口地区受 Binance 限制（HTTP 451）", language),
    guidance: translate(
      "美/加/英/荷/新/港/日出口常受限制，建议将代理节点切换至台湾或非受限欧洲节点后点击下方重试。",
      language,
    ),
    analysisHint: translate("当前出口地区受限（HTTP 451），切换至台湾或非受限欧洲节点并重试后即可启动分析", language),
  };
}

function buildAccessForbiddenCause({ language, egressLabel }: CauseContext): MarketDiagnosticCauseSummary {
  return {
    shortLabel: translate("节点访问受限 (HTTP 403)", language),
    tooltip: translate(MARKET_ACCESS_FORBIDDEN_NOTICE, language),
    egressLabel,
    headline: translate("当前网络出口被 Binance 拒绝访问（HTTP 403）", language),
    guidance: translate("当前出口 IP 被上游拒绝，请更换代理节点后点击下方重试。", language),
    analysisHint: translate("当前出口访问受限（HTTP 403），更换代理节点并重试后即可启动分析", language),
  };
}

function buildRateLimitCause(
  { reason, language, egressLabel }: CauseContext,
  shortLabel: string,
): MarketDiagnosticCauseSummary {
  const translated = translateMarketDiagnosticReason(reason, language);
  return {
    shortLabel,
    tooltip: translated,
    egressLabel,
    headline: translated,
    guidance: translate(
      "当前出口触发上游访问频率限制（热门共享节点常见），等待冷却结束或切换代理节点后点击下方重试。",
      language,
    ),
    analysisHint: translate("当前出口触发限流，等待冷却或切换代理节点后重试即可启动分析", language),
  };
}

function buildServerErrorCause({ reason, language, egressLabel }: CauseContext): MarketDiagnosticCauseSummary {
  const translated = translateMarketDiagnosticReason(reason, language);
  return {
    shortLabel: translate("上游不可用 (HTTP {code})", language, { code: parseHttpServerErrorCode(reason) ?? "" }),
    tooltip: translated,
    egressLabel,
    headline: translated,
    guidance: translate("Binance 上游服务暂时不可用，请稍后重试。", language),
    analysisHint: translate("Binance 上游响应不可用，恢复后即可启动分析", language),
  };
}

function buildProxyErrorCause(
  { language, egressLabel }: CauseContext,
  egress: MarketEgressSnapshot | null | undefined,
): MarketDiagnosticCauseSummary {
  if (egress?.mode === "proxy") {
    return {
      shortLabel: translate("本地代理未响应", language),
      tooltip: egress.proxy_url
        ? translate("系统代理 {proxy} 未响应，请检查代理软件是否正在运行后重试", language, {
            proxy: egress.proxy_url,
          })
        : translate("系统代理未响应，请检查代理软件是否正在运行后重试", language),
      egressLabel,
      headline: egress.proxy_url
        ? translate("本机系统代理 {proxy} 未响应", language, { proxy: egress.proxy_url })
        : translate("本机系统代理未响应", language),
      guidance: translate(
        "系统代理端口无法连通（常见于代理软件已退出但残留系统代理，或监听端口不匹配），请检查代理软件运行状态后点击下方重试。",
        language,
      ),
      analysisHint: translate("本机系统代理未响应，检查代理软件运行状态并重试后即可启动分析", language),
    };
  }
  return {
    shortLabel: translate("代理不通", language),
    tooltip: translate("行情探测代理错误", language),
    egressLabel,
    headline: translate("本机系统代理无法连通", language),
    guidance: translate("请检查代理软件是否正在运行且监听端口一致，确认后点击下方重试。", language),
    analysisHint: translate("本机系统代理未响应，检查代理软件运行状态并重试后即可启动分析", language),
  };
}

function buildTimeoutCause(
  { language, egressLabel }: CauseContext,
  egress: MarketEgressSnapshot | null | undefined,
): MarketDiagnosticCauseSummary {
  if (egress?.mode === "direct") {
    return {
      shortLabel: translate("未开系统代理", language),
      tooltip: translate("当前未开启系统代理（直连超时），请开启系统代理的 HTTP / 混合端口后重试", language),
      egressLabel,
      headline: translate("未检测到系统代理，直连连接超时", language),
      guidance: translate(
        "当前处于直连模式，无法直接访问 Binance；请开启系统代理（HTTP / 混合端口）后点击下方重试。",
        language,
      ),
      analysisHint: translate("未检测到系统代理，开启系统代理并重试后即可启动分析", language),
    };
  }
  if (egress?.mode === "proxy") {
    return {
      shortLabel: translate("代理节点超时", language),
      tooltip: egress.proxy_url
        ? translate("已走系统代理 {proxy} 但连接超时，请检查当前代理节点或分流规则后重试", language, {
            proxy: egress.proxy_url,
          })
        : translate("经系统代理连接超时，请检查当前代理节点或分流规则后重试", language),
      egressLabel,
      headline: egress.proxy_url
        ? translate("经系统代理 {proxy} 连接 Binance 超时", language, { proxy: egress.proxy_url })
        : translate("经系统代理连接 Binance 超时", language),
      guidance: translate(
        "系统代理已开启但未能连通 Binance，请检查当前代理节点可用性、订阅状态或分流规则后点击下方重试。",
        language,
      ),
      analysisHint: translate("当前代理节点连接超时，切换代理节点并重试后即可启动分析", language),
    };
  }
  return {
    shortLabel: translate("探测超时", language),
    tooltip: translate("行情探测请求超时", language),
    egressLabel,
    headline: translate("连接 Binance 行情源超时", language),
    guidance: translate("请检查系统代理（HTTP / 混合端口）是否已开启且节点可用，确认后点击下方重试。", language),
    analysisHint: translate("实时行情连接超时，检查系统代理与节点后重试即可启动分析", language),
  };
}

function buildNetworkErrorCause(
  { language, egressLabel }: CauseContext,
  egress: MarketEgressSnapshot | null | undefined,
): MarketDiagnosticCauseSummary {
  if (egress?.mode === "direct") {
    return {
      shortLabel: translate("未开系统代理", language),
      tooltip: translate("当前未开启系统代理（直连不通），请开启系统代理的 HTTP / 混合端口后重试", language),
      egressLabel,
      headline: translate("未检测到系统代理，直连无法连通 Binance", language),
      guidance: translate(
        "当前处于直连模式，无法直接访问 Binance；请开启系统代理（HTTP / 混合端口）后点击下方重试。",
        language,
      ),
      analysisHint: translate("未检测到系统代理，开启系统代理并重试后即可启动分析", language),
    };
  }
  if (egress?.mode === "proxy") {
    return {
      shortLabel: translate("代理链路不通", language),
      tooltip: egress.proxy_url
        ? translate("经系统代理 {proxy} 连接中断，请检查或更换代理节点后重试", language, {
            proxy: egress.proxy_url,
          })
        : translate("经系统代理连接中断，请检查或更换代理节点后重试", language),
      egressLabel,
      headline: egress.proxy_url
        ? translate("经系统代理 {proxy} 连接 Binance 中断", language, { proxy: egress.proxy_url })
        : translate("经系统代理连接 Binance 中断", language),
      guidance: translate(
        "流量已进入系统代理但连接被重置或中断，请检查当前代理节点或更换节点后点击下方重试。",
        language,
      ),
      analysisHint: translate("当前代理节点连接不通，更换代理节点并重试后即可启动分析", language),
    };
  }
  return {
    shortLabel: translate("网络不通", language),
    tooltip: translate("行情探测网络错误", language),
    egressLabel,
    headline: translate("无法连通 Binance 行情源", language),
    guidance: translate("请检查本机网络与系统代理（HTTP / 混合端口）状态后点击下方重试。", language),
    analysisHint: translate("实时行情连接不通，检查网络与系统代理后重试即可启动分析", language),
  };
}

/**
 * 顶栏新鲜度读数、点击排障浮层与右栏分析禁用提示的同源诊断成因摘要。
 *
 * 结合网关实测的 `market_egress`（直连 vs 系统代理地址）与上游失败码做客观交叉定性：
 * 既不在缺少证据时猜测因果，也在系统代理未开、本地代理死端口、节点超时或地区受限时直指靶心。
 */
export function summarizeMarketDiagnosticCause(
  detail: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
  egress?: MarketEgressSnapshot | null,
): MarketDiagnosticCauseSummary | null {
  const raw = String(detail ?? "").trim();
  if (!raw) return null;
  const reason = extractDiagnosticReason(raw);
  if (!reason) return null;
  const context: CauseContext = { reason, language, egressLabel: formatMarketEgressLabel(egress, language) };

  if (isRegionRestrictedReason(reason)) return buildRegionRestrictedCause(context);
  if (isAccessForbiddenReason(reason)) return buildAccessForbiddenCause(context);
  const rateLimitedSeconds = parseRateLimitedSeconds(reason);
  if (rateLimitedSeconds !== null) {
    return buildRateLimitCause(context, translate("触发限流 ({seconds}s)", language, { seconds: rateLimitedSeconds }));
  }
  const httpRateLimit = /^http_(418|429)$/.exec(reason);
  if (httpRateLimit) {
    return buildRateLimitCause(
      context,
      translate("触发限流 (HTTP {code})", language, { code: httpRateLimit[1] ?? "" }),
    );
  }
  if (parseHttpServerErrorCode(reason) !== null) return buildServerErrorCause(context);
  if (isProxyErrorReason(reason)) return buildProxyErrorCause(context, egress);
  if (isTimeoutReason(reason)) return buildTimeoutCause(context, egress);
  if (isNetworkErrorReason(reason)) return buildNetworkErrorCause(context, egress);
  return null;
}
