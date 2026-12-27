import { canSaveDesktopExport, isDesktopHost, saveDesktopExport, type DesktopTextExportFormat } from "./desktop-bridge";

type TextExportFormat = DesktopTextExportFormat;

export type ExportSaveErrorKind = "write_failed" | "unsupported" | "too_large" | "busy" | "navigated";

export interface ExportSaveOutcome {
  saved: boolean;
  cancelled?: boolean;
  path?: string | null;
  via?: "desktop" | "browser";
  errorKind?: ExportSaveErrorKind;
  maxMb?: string;
}

type ExportErrorOutcome = Pick<ExportSaveOutcome, "errorKind" | "maxMb">;

function parseDesktopExportError(error: unknown): { code: string | null; maxMb: string | null; text: string } {
  if (error && typeof error === "object") {
    const record = error as { code?: unknown; params?: unknown; message?: unknown };
    const params =
      record.params && typeof record.params === "object" ? (record.params as Record<string, unknown>) : null;
    const rawMaxMb = params?.max_mb;
    const maxMb = typeof rawMaxMb === "string" || typeof rawMaxMb === "number" ? String(rawMaxMb) : null;
    if (typeof record.code === "string") {
      return { code: record.code, maxMb, text: record.code };
    }
    if (typeof record.message === "string") {
      return { code: null, maxMb, text: record.message };
    }
  }
  return { code: null, maxMb: null, text: error instanceof Error ? error.message : String(error) };
}

/** 把桌面壳的结构化 ErrorPayload（或旧文本错误）归一成前端可播报的错误类别。 */
export function exportOutcomeFromDesktopError(error: unknown): ExportErrorOutcome {
  const { code, maxMb, text } = parseDesktopExportError(error);
  if (
    code === "error.save_dialog_unsupported" ||
    code === "error.pdf_unsupported" ||
    text.includes("desktop_save_unsupported") ||
    text.includes("not allowed") ||
    text.includes("unknown command")
  ) {
    return { errorKind: "unsupported" };
  }
  if (code === "error.save_dialog_busy") return { errorKind: "busy" };
  if (code === "error.export_too_large") return maxMb ? { errorKind: "too_large", maxMb } : { errorKind: "too_large" };
  if (code === "error.pdf_page_navigated") return { errorKind: "navigated" };
  return { errorKind: "write_failed" };
}

/** 浏览器回退下载的对象 URL 保留窗口（60 秒），覆盖开启「每次下载询问保存位置」的场景。 */
export const BROWSER_DOWNLOAD_REVOKE_DELAY_MS = 60_000;

/** 对过长文件路径做中间省略，保留盘符前缀与末尾文件名。 */
export function formatMiddleEllipsisPath(fullPath: string, maxLen = 58): string {
  if (fullPath.length <= maxLen) return fullPath;
  const sep = fullPath.includes("\\") ? "\\" : "/";
  const parts = fullPath.split(sep).filter(Boolean);
  const fileName = parts[parts.length - 1] ?? fullPath;
  const budget = maxLen - fileName.length - 5;
  if (budget <= 4) {
    const keepStart = Math.max(8, Math.floor((maxLen - 3) / 2));
    const keepEnd = Math.max(8, maxLen - 3 - keepStart);
    return `${fullPath.slice(0, keepStart)}...${fullPath.slice(-keepEnd)}`;
  }
  return `${fullPath.slice(0, budget)}...${sep}${fileName}`;
}

function triggerBrowserDownload(contents: string, fileName: string, mimeType: string): void {
  const blob = new Blob([contents], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), BROWSER_DOWNLOAD_REVOKE_DELAY_MS);
}

async function saveDesktopTextExport(options: {
  fileName: string;
  contents: string;
  format: TextExportFormat;
}): Promise<ExportSaveOutcome> {
  try {
    const result = await saveDesktopExport({
      suggestedFileName: options.fileName,
      contents: options.contents,
      format: options.format,
    });
    if (result.cancelled) {
      return { saved: false, cancelled: true, path: null, via: "desktop" };
    }
    return { saved: Boolean(result.saved), path: result.path, via: "desktop" };
  } catch (error) {
    return {
      saved: false,
      path: null,
      via: "desktop",
      ...exportOutcomeFromDesktopError(error),
    };
  }
}

/**
 * 统一文本导出保存入口：
 * - 桌面宿主走 Tauri 原生保存对话框（默认便携 `data/exports/`），异步返回真实落盘路径或取消态；
 * - 浏览器开发态同步回退为 `Blob + <a download>` 下载至浏览器默认下载目录。
 */
export function saveTextExport(options: {
  fileName: string;
  contents: string;
  format: TextExportFormat;
  mimeType?: string;
}): ExportSaveOutcome | Promise<ExportSaveOutcome> {
  if (canSaveDesktopExport()) {
    return saveDesktopTextExport(options);
  }
  if (isDesktopHost()) {
    return { saved: false, path: null, via: "desktop", errorKind: "unsupported" };
  }
  const mime =
    options.mimeType ?? (options.format === "html" ? "text/html;charset=utf-8" : "text/markdown;charset=utf-8");
  triggerBrowserDownload(options.contents, options.fileName, mime);
  return { saved: true, path: null, via: "browser" };
}

type ExportTranslator = (zh: string, params?: Record<string, string | number>) => string;
type ExportSaveNotifier = {
  success: (message: string, options?: { key?: string; title?: string; dismissAfterMs?: number }) => void;
  error: (message: string, options?: { key?: string; title?: string; dismissAfterMs?: number }) => void;
};
export type DesktopPdfPrintSettled = { outcome?: ExportSaveOutcome | void; error?: unknown };

/** 统一播报导出保存结果（菜单导出与桌面 Ctrl+P 共用同一套路径提示与错误口径）。 */
export function notifyExportSaveOutcome(
  notify: ExportSaveNotifier | null | undefined,
  t: ExportTranslator,
  result: boolean | ExportSaveOutcome | void,
  options: {
    successMessage: string;
    errorMessage: string;
    silentOnUndefined?: boolean;
  },
): void {
  if (result && typeof result === "object" && "saved" in result) {
    if (result.cancelled) {
      return;
    }
    if (result.saved) {
      if (result.path) {
        notify?.success(t("已导出到 {path}", { path: formatMiddleEllipsisPath(result.path) }), {
          key: "document-export",
          title: result.path,
          dismissAfterMs: 8_000,
        });
      } else if (result.via === "browser") {
        notify?.success(t("已下载到浏览器默认下载目录"), { key: "document-export" });
      } else {
        notify?.success(options.successMessage, { key: "document-export" });
      }
      return;
    }
    if (result.errorKind === "unsupported") {
      notify?.error(t("导出失败：桌面宿主不支持保存对话框"), { key: "document-export" });
    } else if (result.errorKind === "too_large") {
      notify?.error(t("导出失败：导出内容超过桌面保存上限（{maxMb} MB）", { maxMb: result.maxMb ?? "?" }), {
        key: "document-export",
      });
    } else if (result.errorKind === "busy") {
      notify?.error(t("导出失败：已有保存对话框正在打开，请先完成当前导出操作"), {
        key: "document-export",
      });
    } else if (result.errorKind === "navigated") {
      notify?.error(t("PDF 导出已取消：保存对话框打开期间页面已跳转"), { key: "document-export" });
    } else if (result.errorKind === "write_failed") {
      notify?.error(t("导出失败：无法写入所选位置"), { key: "document-export" });
    } else {
      notify?.error(options.errorMessage, { key: "document-export" });
    }
    return;
  }
  if (result === false) {
    notify?.error(options.errorMessage, { key: "document-export" });
  } else if (result === undefined && options.silentOnUndefined) {
    return;
  } else {
    notify?.success(options.successMessage, { key: "document-export" });
  }
}

/** 桌面端 Ctrl+P 触发原生 PDF 导出后的统一结果提示（与导出菜单「导出 PDF」完全一致）。 */
export function notifyDesktopPdfExportSettled(
  notify: ExportSaveNotifier | null | undefined,
  t: ExportTranslator,
  settled: DesktopPdfPrintSettled,
): void {
  const errorMessage = t("PDF 导出失败，请稍后重试。");
  if ("error" in settled) {
    const errorOutcome = exportOutcomeFromDesktopError(settled.error);
    if (errorOutcome.errorKind && errorOutcome.errorKind !== "write_failed") {
      notifyExportSaveOutcome(
        notify,
        t,
        { saved: false, path: null, via: "desktop", ...errorOutcome },
        { successMessage: t("已导出 PDF 文档"), errorMessage },
      );
      return;
    }
    notify?.error(errorMessage, { key: "document-export" });
    return;
  }
  notifyExportSaveOutcome(notify, t, settled.outcome, {
    successMessage: t("已导出 PDF 文档"),
    errorMessage,
    silentOnUndefined: true,
  });
}
