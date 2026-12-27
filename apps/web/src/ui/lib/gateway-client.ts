import { currentUiLanguage, tStatic, tWarn } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { getGatewayOrigin, getLocalToken } from "@/ui/lib/runtime-config";

type GatewayErrorKind = "network" | "auth" | "not_found" | "server" | "parse" | "unknown";

/**
 * 错误的**事实**表示：持久错误面（横幅/行内错误/通知）存事实不存句子，
 * 渲染时经 `formatErrorFact` 按当前界面语言组装——语言切换后横幅跟着换面。
 *
 * - `gateway`：原始错误对象 + 主题词，渲染时走 `describeGatewayError` 全套分档；
 * - `key`：zh 词典键 + 插值参数（参数值可以是嵌套的 ErrorFact，组装时先解析）。
 */
export type ErrorFact =
  | { kind: "gateway"; error: unknown; subject: string }
  | { kind: "key"; zh: string; params?: Record<string, string | number | ErrorFact> }
  /** 多条事实并成一段（分隔符本身与语言无关，如句间空格）；每一条各自按语言组装。 */
  | { kind: "joined"; items: ErrorFact[]; separator?: string };

/** 语言切换后仍能按词典重译的错误：`message` 携带的是 zh 词典键本身。 */
export class KeyedError extends Error {
  readonly zhKey: string;
  constructor(zhKey: string) {
    super(zhKey);
    this.name = "KeyedError";
    this.zhKey = zhKey;
  }
}

/**
 * 可渲染的消息：事实（词典键/网关错误）或**网关原话**。
 *
 * 原话只能直接上屏——它是网关按请求语言生成的句子，前端没有键可重译；其余一律用事实。
 */
export type MessageFact = string | ErrorFact;

/**
 * 把 zh 词典键包成事实（`keyFact("已保存")`）。
 *
 * 比裸字符串更明确：裸字符串可以是网关原话（不该再翻译），键事实一定走词典。
 * 存进状态槽时用它，语言切换后才重译得回来。
 */
export function keyFact(zh: string, params?: Record<string, string | number | ErrorFact>): ErrorFact {
  return params === undefined ? { kind: "key", zh } : { kind: "key", zh, params };
}

function serializeFactValue(value: unknown, seen: WeakSet<object>): unknown {
  if (value instanceof KeyedError) {
    return { name: value.name, message: value.message, zhKey: value.zhKey };
  }
  if (value instanceof GatewayRequestError) {
    return {
      name: value.name,
      message: value.message,
      status: value.status,
      kind: value.kind,
    };
  }
  if (value instanceof GatewayTimeoutError) {
    return { name: value.name, message: value.message, timeoutMs: value.timeoutMs };
  }
  if (value instanceof Error || (typeof DOMException !== "undefined" && value instanceof DOMException)) {
    const extra = value as { name: string; message: string; status?: unknown; kind?: unknown };
    return {
      name: extra.name,
      message: extra.message,
      status: typeof extra.status === "number" ? extra.status : undefined,
      kind: typeof extra.kind === "string" ? extra.kind : undefined,
    };
  }
  if (typeof value !== "object" || value === null) {
    return value;
  }
  if (seen.has(value)) {
    return "[Circular]";
  }
  seen.add(value);
  if (Array.isArray(value)) {
    return value.map((item) => serializeFactValue(item, seen));
  }
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, serializeFactValue(v, seen)]));
}

/**
 * 消息的稳定标识：字符串原样；事实按内容（含非可枚举的 Error 字段并防御循环引用）——
 * 同一句话的两次渲染拿到同一个 id，列表去重与一次性通知的"到期只收自己"都依赖这一点。
 */
export function messageFactId(fact: MessageFact): string {
  return typeof fact === "string" ? fact : JSON.stringify(serializeFactValue(fact, new WeakSet()));
}

/** 把事实组装成当前界面语言的句子；参数里的嵌套事实先解析成句子。 */
export function formatErrorFact(fact: MessageFact): string {
  // 网关原话在 en-US 下已是英文句子（无中文字符），不走 tWarn 以免把非词典键误报成漏翻。
  if (typeof fact === "string") return isChineseDisplayMessage(fact) ? tWarn(fact) : tStatic(fact);
  if (fact.kind === "joined") {
    return fact.items.map(formatErrorFact).join(fact.separator ?? " ");
  }
  if (fact.kind === "key") {
    const params = Object.fromEntries(
      Object.entries(fact.params ?? {}).map(([name, value]) => [
        name,
        typeof value === "object" && value !== null && "kind" in value ? formatErrorFact(value) : value,
      ]),
    );
    return tWarn(fact.zh, params);
  }
  return describeGatewayError(fact.error, fact.subject);
}

/** 把已捕获的错误打包成事实：`subject` 是出错的服务/动作的主题词。 */
export function gatewayErrorFact(error: unknown, subject: string): ErrorFact {
  return { kind: "gateway", error, subject };
}

/** 网关请求的默认预算：单次超时、可重试请求的次数与退避间隔。 */
const GATEWAY_CONFIG = {
  requestTimeoutMs: 30_000,
  maxRetry: 2,
  retryBackoffMs: 1_000,
} as const;

/** 保留判据供查证：zh 面的 subject 与消息之间不插空格（EN 面走模板句）。 */
function subjectEndsWithChinese(subject: string): boolean {
  return /[\u3400-\u9fff]$/u.test(subject);
}

/**
 * zh 面复刻原 `subjectMessage` 的空格判据：非 CJK 结尾的 subject（DeepSeek/Gateway）与消息
 * 之间有一个空格；EN 面由模板句自带空格，subject 原样传。
 */
function localizedSubject(subject: string): string {
  const localized = tWarn(subject);
  if (currentUiLanguage() === "zh-CN" && !subjectEndsWithChinese(localized)) {
    return `${localized} `;
  }
  return localized;
}

const GATEWAY_ERROR_MESSAGES = {
  // 组句是词典键（"{subject}…"），两种语言各自插值；subject 过 tWarn（"设置"→"Settings"）。
  unreachable: (subject: string) => tWarn("{subject}当前不可达。", { subject: localizedSubject(subject) }),
  network: (subject: string) =>
    tWarn("{subject}未启动、地址错误，或当前网络不可达。", { subject: localizedSubject(subject) }),
  auth: (subject: string) =>
    tWarn("{subject}本地 token 不匹配，请重新启动 Prophex（启动时会注入本地 token）。", {
      subject: localizedSubject(subject),
    }),
  notFound: (subject: string) =>
    tWarn("{subject}接口不存在，可能是 Gateway 地址错误或前后端版本不一致。", {
      subject: localizedSubject(subject),
    }),
  server: (subject: string) =>
    tWarn("{subject}接口异常，请检查 Gateway 运行日志。", { subject: localizedSubject(subject) }),
  unavailable: (subject: string) => tWarn("{subject}当前不可用。", { subject: localizedSubject(subject) }),
  malformed: (subject: string) =>
    tWarn("{subject}回包读不出（响应不是合法 JSON）。", { subject: localizedSubject(subject) }),
  timeout: (subject: string) => tWarn("{subject}请求超时，请稍后重试。", { subject: localizedSubject(subject) }),
} as const;

export class GatewayRequestError extends Error {
  status?: number;
  detail?: unknown;
  kind: GatewayErrorKind;

  constructor(
    message: string,
    { status, kind, detail }: { status?: number; kind: GatewayErrorKind; detail?: unknown },
  ) {
    super(message);
    this.name = "GatewayRequestError";
    this.status = status;
    this.kind = kind;
    this.detail = detail;
  }
}

class GatewayTimeoutError extends Error {
  timeoutMs: number;

  constructor(message: string, { timeoutMs }: { timeoutMs: number }) {
    super(message);
    this.name = "GatewayTimeoutError";
    this.timeoutMs = timeoutMs;
  }
}

function buildGatewayUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) {
    return path;
  }
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${getGatewayOrigin()}${normalizedPath}`;
}

/** 把本地令牌附加到请求头；所有 HTTP 与流式请求共用这一处规则。 */
function applyGatewayAuth(headers: Headers): Headers {
  const token = getLocalToken();
  if (token) {
    headers.set("X-Prophex-Token", token);
  }
  return headers;
}

/** 生成带令牌的普通对象请求头，供裸 fetch / SSE 调用方展开使用。 */
export function gatewayAuthHeaders(initial: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { ...initial };
  const token = getLocalToken();
  if (token) {
    headers["X-Prophex-Token"] = token;
  }
  return headers;
}

/** WebSocket 子协议列表；令牌只走 `Sec-WebSocket-Protocol`，不进 URL。 */
export function gatewayWebSocketProtocols(): string[] {
  const token = getLocalToken();
  return token ? ["prophex-v1", token] : [];
}

function getGatewayHeaders(initHeaders?: HeadersInit, { json = true }: { json?: boolean } = {}) {
  const headers = new Headers(initHeaders);
  if (json && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return applyGatewayAuth(headers);
}

function mapGatewayErrorKind(status?: number): GatewayErrorKind {
  if (status === 401 || status === 403) return "auth";
  if (status === 404) return "not_found";
  if (typeof status === "number" && status >= 500) return "server";
  return "unknown";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** 服务端给出的这句话能不能直接念给用户听：中文就是能。 */
function isChineseDisplayMessage(value: string): boolean {
  return /[\u3400-\u9fff]/u.test(value);
}

/**
 * 服务端消息按**界面语言**判读：zh 面认中文（既有口径）；en 面的网关用户消息是英文——
 * 含小写字母与空格的才算编排过的句子，纯错误码（`invalid_local_token`）交给分档文案。
 */
export function isLocalizedDisplayMessage(value: string, language: OutputLanguage): boolean {
  if (language === "zh-CN") return isChineseDisplayMessage(value);
  return /[a-z]/.test(value) && value.includes(" ");
}

function unpackGatewayError(body: unknown, fallback: string): { message: string; detail?: unknown } {
  const outer = isRecord(body) ? body : {};
  // FastAPI wraps HTTPException.detail once. Our API error envelope is the
  // nested value, while validation errors keep their detail at the outer level.
  const nested = isRecord(outer.detail) && typeof outer.detail.message === "string" ? outer.detail : outer;
  return {
    message: typeof nested.message === "string" ? nested.message : fallback,
    detail: nested.detail ?? outer.detail,
  };
}

function toGatewayRequestError(err: unknown, fallbackMessage: string): GatewayRequestError {
  if (err instanceof GatewayRequestError) {
    return err;
  }
  if (isAbortLike(err) || (err instanceof Error && err.name === "TypeError")) {
    return new GatewayRequestError(fallbackMessage, { kind: "network" });
  }
  if (err instanceof Error && err.name === "SyntaxError") {
    // 2xx 但 body 不是合法 JSON：网关活着，是回包读不出。让它塌进"不可用"那一档，
    // 就是把契约被破坏说成服务在离线。
    return new GatewayRequestError(err.message, { kind: "parse" });
  }
  if (err instanceof Error) {
    const errWithStatus = err as Error & { status?: unknown };
    const status = typeof errWithStatus.status === "number" ? errWithStatus.status : undefined;
    return new GatewayRequestError(err.message || fallbackMessage, {
      status,
      kind: mapGatewayErrorKind(status),
    });
  }
  return new GatewayRequestError(fallbackMessage, { kind: "unknown" });
}

export function describeGatewayError(error: unknown, subject = "Gateway"): string {
  if (error instanceof KeyedError) {
    // 携带词典键的错误：按当前语言重译——语言切换后仍是对的那句。
    return tWarn(error.zhKey);
  }
  if (error instanceof GatewayTimeoutError) {
    return GATEWAY_ERROR_MESSAGES.timeout(subject);
  }
  const requestError = toGatewayRequestError(error, GATEWAY_ERROR_MESSAGES.unreachable(subject));
  if (requestError.kind === "network") {
    return GATEWAY_ERROR_MESSAGES.network(subject);
  }
  // 本地 token 的提示更有指向性（点名了环境变量），所以 auth 一档仍用本地文案。
  if (requestError.kind === "auth") {
    return GATEWAY_ERROR_MESSAGES.auth(subject);
  }
  // 回包读不出是**契约被破坏**，不是服务离线：那句"当前不可用"会把人引去重启网关。
  if (requestError.kind === "parse") {
    return GATEWAY_ERROR_MESSAGES.malformed(subject);
  }
  // 其余情况**服务端说了什么就说什么**：通用文案只在服务端没给出可显示消息时兜底。
  // 404 不能一律翻译成"接口不存在，可能是地址错误或前后端版本不一致"——真实的 404 往往是
  // 语义错误，例如新增自选时网关如实回「未找到交易对 DOGE」（error=symbol_not_found），
  // 那句话会把它说成"接口/版本问题"，把人引向排查网关。
  // 网关按 system.language 出用户消息：判读随界面语言走（zh 面认中文，
  // en 面认"含空格与小写字母"的英文句子——纯错误码仍交给分档文案）。
  if (isLocalizedDisplayMessage(requestError.message, currentUiLanguage())) {
    return requestError.message;
  }
  if (requestError.kind === "not_found") {
    return GATEWAY_ERROR_MESSAGES.notFound(subject);
  }
  if (requestError.kind === "server") {
    return GATEWAY_ERROR_MESSAGES.server(subject);
  }
  return GATEWAY_ERROR_MESSAGES.unavailable(subject);
}

function isAbortLike(value: unknown): boolean {
  return typeof value === "object" && value !== null && (value as { name?: unknown }).name === "AbortError";
}

function toAbortError(cause?: unknown): DOMException | Error {
  if (isAbortLike(cause)) {
    return cause as DOMException | Error;
  }
  return new DOMException("The operation was aborted.", "AbortError");
}

function sleepWithSignal(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(toAbortError(signal.reason));
  }
  return new Promise<void>((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(toAbortError(signal?.reason));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

export async function fetchGatewayJson<T>(
  path: string,
  init?: RequestInit & {
    signal?: AbortSignal;
    timeoutMs?: number;
    /** Opt in only for a write endpoint with a documented idempotency contract. */
    retry?: boolean;
  },
): Promise<T> {
  const { retry: retryRequested, timeoutMs: requestedTimeoutMs, ...requestInit } = init ?? {};
  const timeoutMs = requestedTimeoutMs ?? GATEWAY_CONFIG.requestTimeoutMs;
  const externalSignal = requestInit.signal ?? undefined;
  const method = (requestInit.method ?? "GET").toUpperCase();
  // A response can be lost after the server completed a POST. Until an endpoint
  // offers an idempotency key, retrying that request could duplicate user work.
  const mayRetry = retryRequested ?? (method === "GET" || method === "HEAD");
  const attempts = mayRetry ? GATEWAY_CONFIG.maxRetry : 0;
  let lastError: GatewayRequestError | null = null;
  for (let attempt = 0; attempt <= attempts; attempt++) {
    if (externalSignal?.aborted) {
      throw toAbortError(externalSignal.reason);
    }
    try {
      return await _performFetchAttempt<T>(path, requestInit, timeoutMs, externalSignal);
    } catch (err) {
      if (externalSignal?.aborted) {
        throw toAbortError(err);
      }
      if (err instanceof GatewayTimeoutError) throw err;
      lastError = toGatewayRequestError(err, "Gateway request failed.");
      if (mayRetry && (lastError.kind === "network" || lastError.kind === "server") && attempt < attempts) {
        await sleepWithSignal(GATEWAY_CONFIG.retryBackoffMs, externalSignal);
        continue;
      }
      throw lastError;
    }
  }
  throw lastError ?? new GatewayRequestError("Gateway request failed.", { kind: "unknown" });
}

// 默认超时与外部取消保护覆盖整个请求与响应体 JSON 解析周期。
async function _performFetchAttempt<T>(
  path: string,
  requestInit: RequestInit,
  timeoutMs: number,
  externalSignal?: AbortSignal,
): Promise<T> {
  const timeoutController = new AbortController();
  const timeoutTimer = setTimeout(() => timeoutController.abort(), timeoutMs);
  const combinedSignal = externalSignal ? anySignal([externalSignal, timeoutController.signal]) : null;
  const requestSignal = combinedSignal?.signal ?? timeoutController.signal;
  try {
    const response = await fetch(buildGatewayUrl(path), {
      ...requestInit,
      signal: requestSignal,
      headers: getGatewayHeaders(requestInit.headers),
    });
    if (!response.ok) {
      await _handleHttpError(response);
    }
    return (await response.json()) as T;
  } catch (err) {
    if (externalSignal?.aborted) {
      throw toAbortError(err);
    }
    if (timeoutController.signal.aborted) {
      throw new GatewayTimeoutError(GATEWAY_ERROR_MESSAGES.timeout("Gateway"), { timeoutMs });
    }
    throw err;
  } finally {
    clearTimeout(timeoutTimer);
    combinedSignal?.cleanup();
  }
}

// 后端错误信封统一为 ApiError.model_dump()
// 结构为 {error: string, message: string, detail?: ...}
// 优先取 message 字段，回退到 detail（兼容旧格式），再回退到 statusText
async function _handleHttpError(response: Response): Promise<never> {
  const body: unknown = await response.json().catch(() => ({ message: response.statusText }));
  const error = unpackGatewayError(body, response.statusText);
  throw new GatewayRequestError(error.message, {
    status: response.status,
    kind: mapGatewayErrorKind(response.status),
    detail: error.detail,
  });
}

interface CombinedAbortSignal {
  signal: AbortSignal;
  cleanup: () => void;
}

function anySignal(signals: AbortSignal[]): CombinedAbortSignal {
  const controller = new AbortController();
  const handlers = new Map<AbortSignal, () => void>();
  const cleanup = () => {
    for (const [signal, handler] of handlers) {
      signal.removeEventListener("abort", handler);
    }
    handlers.clear();
  };
  const abortFrom = (signal: AbortSignal) => {
    controller.abort(signal.reason);
    cleanup();
  };

  for (const signal of signals) {
    if (signal.aborted) {
      abortFrom(signal);
      break;
    }
    const handler = () => abortFrom(signal);
    handlers.set(signal, handler);
    signal.addEventListener("abort", handler, { once: true });
  }
  return { signal: controller.signal, cleanup };
}
