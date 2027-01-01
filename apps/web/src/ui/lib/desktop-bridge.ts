import { createLogger } from "@/ui/lib/logger";

const log = createLogger("desktop-bridge");

interface DesktopFocusAlertPayload {
  symbol: string | null;
  alert_id: string | null;
  open_popover: boolean;
}

export interface DesktopBootStatePayload {
  stage: string;
  title?: string;
  detail?: string;
  error?: {
    code?: string;
    message?: string;
  } | null;
}

interface DesktopPdfExportResult {
  saved: boolean;
  cancelled: boolean;
  path: string | null;
}

export type DesktopTextExportFormat = "html" | "markdown";
type DesktopSaveExportResult = DesktopPdfExportResult;

let activeDesktopPdfExports = 0;

/** 桌面原生 PDF 导出是否正在进行（含保存对话框打开与 WebView2 打印阶段）。 */
export function isDesktopPdfExporting(): boolean {
  return activeDesktopPdfExports > 0;
}

interface TauriGlobal {
  core?: {
    invoke?: <T = unknown>(command: string, args?: Record<string, unknown>) => Promise<T>;
  };
  event?: {
    listen?: <T = unknown>(event: string, handler: (payload: { payload: T }) => void) => Promise<() => void>;
  };
}

declare global {
  interface Window {
    __PROPHEX_DESKTOP__?: boolean;
    __TAURI__?: TauriGlobal;
  }
}

function getTauriGlobal(): TauriGlobal | undefined {
  if (typeof window === "undefined") return undefined;
  return window.__TAURI__;
}

/** 当前是否运行在 Prophex Tauri 桌面宿主中；只有 Rust 注入的标记是身份来源。 */
export function isDesktopHost(): boolean {
  if (typeof window === "undefined") return false;
  return window.__PROPHEX_DESKTOP__ === true;
}

/** 是否刚由桌面端纯纸白启动过渡动画交棒进入工作台。 */
export function isDesktopHandoff(): boolean {
  if (typeof document === "undefined") return false;
  return document.documentElement.classList.contains("is-desktop-handoff");
}

export function clearDesktopHandoff(): void {
  if (typeof document === "undefined" || typeof window === "undefined") return;
  document.documentElement.classList.remove("is-desktop-handoff");
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.has("desktop_handoff")) {
      url.searchParams.delete("desktop_handoff");
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    }
  } catch (error: unknown) {
    log.debug("Failed to normalize desktop handoff URL", { error: String(error) });
  }
}

async function invokeDesktop<T = unknown>(command: string, args?: Record<string, unknown>): Promise<T | undefined> {
  const invoke = getTauriGlobal()?.core?.invoke;
  if (typeof invoke !== "function") return undefined;
  try {
    return await invoke<T>(command, args);
  } catch (error: unknown) {
    log.debug("Desktop IPC command failed", { command, error: String(error) });
    return undefined;
  }
}

export function minimizeDesktopWindow(): void {
  void invokeDesktop("desktop_window_minimize");
}

export async function toggleMaximizeDesktopWindow(): Promise<boolean> {
  const result = await invokeDesktop<boolean>("desktop_window_toggle_maximize");
  return result === true;
}

export async function isDesktopWindowMaximized(): Promise<boolean> {
  const result = await invokeDesktop<boolean>("desktop_window_is_maximized");
  return result === true;
}

export function hideDesktopWindowToTray(): void {
  void invokeDesktop("desktop_window_hide_to_tray");
}

export function openDesktopDataDir(): void {
  void invokeDesktop("desktop_open_data_dir");
}

/** 提醒列表、静音开关或语言变化后即时通知托盘刷新状态与徽章。 */
export function notifyDesktopStateChanged(): void {
  if (!isDesktopHost()) return;
  void invokeDesktop("desktop_sync_state");
}

/** 当前宿主是否支持通过 Tauri IPC 直接调用 WebView2 原生 PDF 导出。 */
export function canExportDesktopPdf(): boolean {
  return typeof getTauriGlobal()?.core?.invoke === "function";
}

/** 当前宿主是否支持通过 Tauri IPC 弹出原生保存对话框写入 HTML/Markdown。 */
export function canSaveDesktopExport(): boolean {
  return typeof getTauriGlobal()?.core?.invoke === "function";
}

/** 在桌面壳中弹出原生保存框并调用 WebView2 `PrintToPdf` 导出纵向 A4 PDF。 */
export async function exportDesktopPdf(suggestedFileName: string): Promise<DesktopPdfExportResult | null> {
  const invoke = getTauriGlobal()?.core?.invoke;
  if (typeof invoke !== "function") return null;
  activeDesktopPdfExports += 1;
  try {
    return await invoke<DesktopPdfExportResult>("desktop_export_pdf", { suggestedFileName });
  } finally {
    activeDesktopPdfExports = Math.max(0, activeDesktopPdfExports - 1);
  }
}

/** 在桌面壳中弹出原生保存框（默认目录为便携 data/exports）并落盘 UTF-8 文本文件。 */
export async function saveDesktopExport(args: {
  suggestedFileName: string;
  contents: string;
  format: DesktopTextExportFormat;
}): Promise<DesktopSaveExportResult> {
  const invoke = getTauriGlobal()?.core?.invoke;
  if (typeof invoke !== "function") {
    throw new Error("desktop_save_unsupported");
  }
  return invoke<DesktopSaveExportResult>("desktop_save_text_export", args);
}

function subscribeDesktopEvent<T>(eventName: string, handler: (payload: T) => void): () => void {
  const listen = getTauriGlobal()?.event?.listen;
  if (typeof listen !== "function") return () => undefined;
  let disposed = false;
  let unlisten: (() => void) | null = null;
  void listen<T>(eventName, (event) => {
    if (!disposed) handler(event.payload);
  })
    .then((fn) => {
      if (disposed) {
        fn();
      } else {
        unlisten = fn;
      }
    })
    .catch((error: unknown) => {
      log.debug("Desktop event listen skipped", { eventName, error: String(error) });
    });
  return () => {
    disposed = true;
    if (unlisten) {
      unlisten();
      unlisten = null;
    }
  };
}

export function subscribeDesktopFocusAlert(handler: (payload: DesktopFocusAlertPayload) => void): () => void {
  return subscribeDesktopEvent<DesktopFocusAlertPayload>("prophex://focus-alert", handler);
}

export function subscribeDesktopSoundMutedChanged(handler: (muted: boolean) => void): () => void {
  return subscribeDesktopEvent<boolean>("prophex://sound-muted-changed", handler);
}

export function subscribeDesktopAlertsChanged(handler: () => void): () => void {
  return subscribeDesktopEvent<boolean>("prophex://alerts-changed", () => handler());
}

export function subscribeDesktopBootState(handler: (payload: DesktopBootStatePayload) => void): () => void {
  return subscribeDesktopEvent<DesktopBootStatePayload>("prophex://boot-state", handler);
}
