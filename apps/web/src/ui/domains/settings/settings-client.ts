import type {
  DeepSeekModelSettings_Output,
  DiagnosticsExportResponse,
  DiagnosticsSummary,
  MigrationsStatus,
  PromptTemplateSettings,
  RuntimeStatus,
  SettingsActionResponse,
  SettingsData,
  SystemLogEntry,
} from "@/generated/gateway-response-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";

export type ThinkingLevel = "off" | "low" | "high" | "max";

export type DeepSeekModelResponse = DeepSeekModelSettings_Output;
export type PromptTemplateResponse = PromptTemplateSettings;
export type SettingsDataResponse = SettingsData;
export type DiagnosticsSummaryResponse = DiagnosticsSummary;
export type SystemLogEntryResponse = SystemLogEntry;
export type MigrationsStatusResponse = MigrationsStatus;
export type RuntimeStatusResponse = RuntimeStatus;

/**
 * `PUT /settings` 的载荷形状：设置里**能改**的那几块。
 *
 * 刻意不是 `SettingsDataResponse`：响应里带着只读面（`prompt_templates` 与 `capabilities`），
 * 把它们回传既没有意义，也会让"这是一次改不动的编辑"这个判断多一层噪音（网关对带了改动的
 * 模板会 422）。类型在这里说清哪一半是能写的，省得调用方自己记得剔。
 */
export type SettingsUpdatePayload = Omit<SettingsDataResponse, "prompt_templates" | "capabilities">;

const SETTINGS_COALESCE_WINDOW_MS = 1_500;
const SETTINGS_CHANNEL_NAME = "prophex:settings";
let inFlightSettingsRequest: Promise<SettingsDataResponse> | null = null;
let cachedSettingsRecord: { data: SettingsDataResponse; expiresAt: number } | null = null;
let settingsInvalidationBound = false;
let settingsBroadcastChannel: BroadcastChannel | null | undefined;

function getSettingsBroadcastChannel(): BroadcastChannel | null {
  if (settingsBroadcastChannel !== undefined) return settingsBroadcastChannel;
  if (typeof BroadcastChannel === "undefined" || typeof window === "undefined") {
    settingsBroadcastChannel = null;
    return null;
  }
  try {
    const channel = new BroadcastChannel(SETTINGS_CHANNEL_NAME);
    channel.onmessage = (event: MessageEvent<{ type?: unknown; settings?: unknown }>) => {
      if (event.data?.type === "settings-updated") {
        invalidateSettingsCache();
        window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: event.data.settings ?? null }));
      }
    };
    settingsBroadcastChannel = channel;
  } catch {
    settingsBroadcastChannel = null;
  }
  return settingsBroadcastChannel;
}

function broadcastSettingsUpdate(settings: SettingsDataResponse): void {
  try {
    getSettingsBroadcastChannel()?.postMessage({ type: "settings-updated", settings });
  } catch (error: unknown) {
    logger.debug("broadcast settings update failed", { error: String(error) });
  }
}

function ensureSettingsInvalidationListeners(): void {
  if (settingsInvalidationBound || typeof window === "undefined") return;
  settingsInvalidationBound = true;
  getSettingsBroadcastChannel();
  window.addEventListener("prophex:settings-updated", invalidateSettingsCache);
  window.addEventListener("prophex:model-status-updated", invalidateSettingsCache);
  window.addEventListener("prophex:test-reset", invalidateSettingsCache);
}

function invalidateSettingsCache(): void {
  inFlightSettingsRequest = null;
  cachedSettingsRecord = null;
}

function withCallerSignal<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) {
    return Promise.reject(new DOMException("The operation was aborted.", "AbortError"));
  }
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(new DOMException("The operation was aborted.", "AbortError"));
    signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener("abort", onAbort);
        resolve(value);
      },
      (error: unknown) => {
        signal.removeEventListener("abort", onAbort);
        reject(error);
      },
    );
  });
}

export async function loadSettings(options?: { signal?: AbortSignal; force?: boolean }) {
  ensureSettingsInvalidationListeners();
  const { signal, force = false } = options ?? {};
  if (force) {
    invalidateSettingsCache();
  } else if (cachedSettingsRecord && Date.now() < cachedSettingsRecord.expiresAt) {
    return withCallerSignal(Promise.resolve(cachedSettingsRecord.data), signal);
  }
  if (!inFlightSettingsRequest) {
    const request = fetchGatewayJson<{ data: SettingsDataResponse }>("/api/v1/settings")
      .then((envelope) => {
        if (inFlightSettingsRequest === request) {
          cachedSettingsRecord = {
            data: envelope.data,
            expiresAt: Date.now() + SETTINGS_COALESCE_WINDOW_MS,
          };
        }
        return envelope.data;
      })
      .finally(() => {
        if (inFlightSettingsRequest === request) {
          inFlightSettingsRequest = null;
        }
      });
    inFlightSettingsRequest = request;
  }
  return withCallerSignal(inFlightSettingsRequest, signal);
}
export async function saveSettings(payload: SettingsUpdatePayload, options?: { signal?: AbortSignal }) {
  invalidateSettingsCache();
  const next = (
    await fetchGatewayJson<{ data: SettingsDataResponse }>("/api/v1/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
      ...options,
    })
  ).data;
  cachedSettingsRecord = { data: next, expiresAt: Date.now() + SETTINGS_COALESCE_WINDOW_MS };
  broadcastSettingsUpdate(next);
  return next;
}

export async function resetSettings(options?: { signal?: AbortSignal }) {
  invalidateSettingsCache();
  const next = (
    await fetchGatewayJson<{ data: SettingsDataResponse }>("/api/v1/settings/reset", { method: "POST", ...options })
  ).data;
  cachedSettingsRecord = { data: next, expiresAt: Date.now() + SETTINGS_COALESCE_WINDOW_MS };
  broadcastSettingsUpdate(next);
  return next;
}
/**
 * 模型动作（测试连接 / 拉取模型列表）的客户端预算。网关那侧按设置里的
 * `provider_request_timeout_seconds` 等待上游（默认 1800s），30s 的全局超时会先把一次
 * 正常但稍慢的动作说成超时。「测试连接」是一次真实推理调用（关掉思考的最小请求），
 * 「刷新模型」是零 token 的 GET /models；推理端点偶发排队时动作可能超过半分钟，
 * 3 分钟是界面的等待上限：到点才说超时，不再在网关还没答之前先替它判死。
 */
export interface ModelProbePayload {
  base_url?: string;
  model?: string;
  thinking_level?: ThinkingLevel;
  api_key?: string | null;
}

export const MODEL_ACTION_TIMEOUT_MS = 180_000;

export async function testModel(payload?: ModelProbePayload, options?: { signal?: AbortSignal }) {
  invalidateSettingsCache();
  return fetchGatewayJson<SettingsActionResponse>("/api/v1/settings/model/test", {
    method: "POST",
    timeoutMs: MODEL_ACTION_TIMEOUT_MS,
    ...(payload ? { body: JSON.stringify(payload) } : {}),
    ...options,
  });
}
export async function refreshModelModels(payload?: ModelProbePayload, options?: { signal?: AbortSignal }) {
  invalidateSettingsCache();
  return fetchGatewayJson<SettingsActionResponse>("/api/v1/settings/model/models", {
    method: "POST",
    timeoutMs: MODEL_ACTION_TIMEOUT_MS,
    ...(payload ? { body: JSON.stringify(payload) } : {}),
    ...options,
  });
}
export async function clearModelKey(options?: { signal?: AbortSignal }) {
  invalidateSettingsCache();
  return fetchGatewayJson<SettingsActionResponse>("/api/v1/settings/model/clear-key", { method: "POST", ...options });
}
/**
 * 「立即检查」那一次诊断会同步刷新行情快照（`refresh_readiness(force=True)`）：两次上游调用、
 * 各自带 30s 读超时与重试。它背后是一个显式按下的按钮且有自己的进行中状态，30s 全局超时会先
 * 替网关判死。不刷新（`refresh=false`）的轮询仍走全局值——那条本来就该快。
 */
export const DIAGNOSTICS_REFRESH_TIMEOUT_MS = 120_000;
const DIAGNOSTICS_EXPORT_TIMEOUT_MS = 60_000;

export async function loadDiagnosticsSummary(
  refresh = false,
  options?: { signal?: AbortSignal; probeModel?: boolean },
) {
  const { probeModel, ...fetchOptions } = options ?? {};
  const params = new URLSearchParams();
  if (refresh) params.set("refresh", "true");
  // probe_model 独立于 refresh：只刷新模型连通性（后端走零 token 的 GET /models），
  // 不触发行情探测，供只关心模型状态的心跳使用。
  if (probeModel) params.set("probe_model", "true");
  const query = params.toString();
  return (
    await fetchGatewayJson<{ data: DiagnosticsSummaryResponse }>(
      `/api/v1/diagnostics/summary${query ? `?${query}` : ""}`,
      refresh || probeModel ? { ...fetchOptions, timeoutMs: DIAGNOSTICS_REFRESH_TIMEOUT_MS } : fetchOptions,
    )
  ).data;
}
export async function loadSystemLogs(options?: { signal?: AbortSignal }) {
  return (await fetchGatewayJson<{ items: SystemLogEntryResponse[] }>("/api/v1/system/logs", options)).items;
}
export async function loadMigrations(options?: { signal?: AbortSignal }) {
  return (await fetchGatewayJson<{ data: MigrationsStatusResponse }>("/api/v1/system/migrations", options)).data;
}
export async function loadRuntimeStatus(options?: { signal?: AbortSignal }) {
  return (await fetchGatewayJson<{ data: RuntimeStatusResponse }>("/api/v1/runtime/status", options)).data;
}
export async function exportDiagnosticsBundle(options?: { signal?: AbortSignal }) {
  return fetchGatewayJson<DiagnosticsExportResponse>("/api/v1/system/diagnostics/export", {
    method: "POST",
    timeoutMs: DIAGNOSTICS_EXPORT_TIMEOUT_MS,
    ...options,
  });
}
