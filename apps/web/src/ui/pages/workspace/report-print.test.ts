import { afterEach, describe, expect, it, vi } from "vitest";

import { notifyDesktopPdfExportSettled } from "@/ui/lib/export-save";
import {
  EXPORT_DOCUMENT_ADAPTATIONS,
  REPORT_PRINT_COLLAPSE_SELECTOR,
  printWithCollapsedDetails,
  registerPrintLifecycle,
  reportExportBaseName,
} from "@/ui/domains/report/report-export";

describe("报告纸面打印生命周期与样式契约", () => {
  afterEach(() => {
    window.dispatchEvent(new Event("afterprint"));
    delete window.__TAURI__;
    document.title = "Prophex";
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  it("formats serial-numbered export base names with legacy fallback", () => {
    expect(
      reportExportBaseName({
        document_no: "PX-TA-20261211-001",
        report_id: "rpt_1",
        symbol: "BTCUSDT",
        updated_at: "2026-12-11T19:47:13Z",
      }),
    ).toBe("Prophex_PX-TA-20261211-001_BTCUSDT");

    expect(
      reportExportBaseName({
        document_no: null,
        report_id: "rpt_legacy",
        symbol: "ETHUSDT",
        updated_at: "2026-12-11T19:47:13Z",
      }),
    ).toBe("Prophex_Report_ETHUSDT_2026-12-11_rpt_legacy");
  });

  it("sets serial document.title for Save-as-PDF without losing original title on beforeprint and restores on afterprint", () => {
    document.title = "Prophex";
    document.body.innerHTML = `
      <article class="report-page">
        <details class="report-page__details" open><summary>数据明细</summary></details>
      </article>`;
    const details = document.querySelector<HTMLDetailsElement>("details.report-page__details");
    const unmount = registerPrintLifecycle(REPORT_PRINT_COLLAPSE_SELECTOR, "Prophex_PX-TA-20261211-001_BTCUSDT");
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      cb(0);
      return 1;
    });
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {
      window.dispatchEvent(new Event("beforeprint"));
      expect(document.title).toBe("Prophex_PX-TA-20261211-001_BTCUSDT");
      expect(details?.open).toBe(false);
    });

    printWithCollapsedDetails(REPORT_PRINT_COLLAPSE_SELECTOR, "Prophex_PX-TA-20261211-001_BTCUSDT");

    expect(printSpy).toHaveBeenCalledTimes(1);
    expect(document.title).toBe("Prophex_PX-TA-20261211-001_BTCUSDT");
    window.dispatchEvent(new Event("afterprint"));
    expect(document.title).toBe("Prophex");
    expect(details?.open).toBe(true);
    unmount();
  });

  it("handles direct Ctrl+P via registerPrintLifecycle and ignores inactive workspace layers", () => {
    document.title = "Prophex";
    document.body.innerHTML = `
      <div class="workspace-page-layer">
        <header id="inactive-head"></header>
      </div>
      <div class="workspace-page-layer is-active">
        <header id="active-head"></header>
        <details class="report-page__details" open><summary>数据明细</summary></details>
      </div>`;
    const inactiveHead = document.getElementById("inactive-head");
    const activeHead = document.getElementById("active-head");
    const details = document.querySelector<HTMLDetailsElement>("details.report-page__details");

    const stopInactive = registerPrintLifecycle(
      REPORT_PRINT_COLLAPSE_SELECTOR,
      "Prophex_PX-TA-20261211-999_OLD",
      () => inactiveHead,
    );
    const stopActive = registerPrintLifecycle(
      REPORT_PRINT_COLLAPSE_SELECTOR,
      "Prophex_PX-TA-20261211-002_SOLUSDT",
      () => activeHead,
    );

    window.dispatchEvent(new Event("beforeprint"));
    expect(document.title).toBe("Prophex_PX-TA-20261211-002_SOLUSDT");
    expect(details?.open).toBe(false);

    // 卸载后台非活跃页签不应打断当前活跃页签的打印会话。
    stopInactive();
    expect(document.title).toBe("Prophex_PX-TA-20261211-002_SOLUSDT");

    window.dispatchEvent(new Event("afterprint"));
    expect(document.title).toBe("Prophex");
    expect(details?.open).toBe(true);
    stopActive();
  });

  it("reveals the masthead doc-no stamp and hides duplicate subtitle doc-no in standalone HTML adaptations", () => {
    expect(EXPORT_DOCUMENT_ADAPTATIONS).toContain(".report-page__doc-no-stamp { display: inline-flex; }");
    expect(EXPORT_DOCUMENT_ADAPTATIONS).toContain(".report-page__meta-doc-no { display: none; }");
  });

  it("uses native Tauri desktop_export_pdf when hosted in desktop shell and restores drawers on save, cancel, or error", async () => {
    document.title = "Prophex";
    document.body.innerHTML = `
      <article class="report-page">
        <details class="report-page__details" open><summary>数据明细</summary></details>
      </article>`;
    const details = document.querySelector<HTMLDetailsElement>("details.report-page__details");
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      cb(0);
      return 1;
    });

    const invoke = vi.fn().mockImplementationOnce(async (cmd: string, args?: Record<string, unknown>) => {
      expect(cmd).toBe("desktop_export_pdf");
      expect(args).toEqual({ suggestedFileName: "Prophex_PX-TA-20261211-001_BTCUSDT.pdf" });
      expect(details?.open).toBe(false);
      return { saved: true, cancelled: false, path: "C:\\tmp\\Prophex_PX-TA-20261211-001_BTCUSDT.pdf" };
    });
    window.__TAURI__ = {
      core: { invoke: invoke as <T = unknown>(c: string, a?: Record<string, unknown>) => Promise<T> },
    };

    const saved = await printWithCollapsedDetails(REPORT_PRINT_COLLAPSE_SELECTOR, "Prophex_PX-TA-20261211-001_BTCUSDT");
    expect(saved).toEqual({
      saved: true,
      path: "C:\\tmp\\Prophex_PX-TA-20261211-001_BTCUSDT.pdf",
      via: "desktop",
    });
    expect(printSpy).not.toHaveBeenCalled();
    expect(details?.open).toBe(true);
    expect(document.title).toBe("Prophex");

    invoke.mockResolvedValueOnce({ saved: false, cancelled: true, path: null });
    const cancelled = await printWithCollapsedDetails(
      REPORT_PRINT_COLLAPSE_SELECTOR,
      "Prophex_PX-TA-20261211-001_BTCUSDT",
    );
    expect(cancelled).toEqual({ saved: false, cancelled: true, path: null, via: "desktop" });
    expect(details?.open).toBe(true);

    invoke.mockRejectedValueOnce(new Error("WebView2 failed"));
    await expect(
      printWithCollapsedDetails(REPORT_PRINT_COLLAPSE_SELECTOR, "Prophex_PX-TA-20261211-001_BTCUSDT"),
    ).rejects.toThrow("WebView2 failed");
    expect(details?.open).toBe(true);
    expect(document.title).toBe("Prophex");
  });

  it("emits matching path success toast, silent cancel, and error toast on desktop Ctrl+P", async () => {
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => {
      cb(0);
      return 1;
    });
    const invoke = vi.fn();
    window.__TAURI__ = {
      core: { invoke: invoke as <T = unknown>(c: string, a?: Record<string, unknown>) => Promise<T> },
    };
    const notify = { success: vi.fn(), error: vi.fn() };
    const t = (zh: string, params?: Record<string, string | number>) =>
      params ? zh.replace(/\{(\w+)\}/g, (_, k: string) => String(params[k] ?? "")) : zh;

    const unmount = registerPrintLifecycle(
      REPORT_PRINT_COLLAPSE_SELECTOR,
      "Prophex_PX-TA-20261211-001_BTCUSDT",
      undefined,
      (settled) => notifyDesktopPdfExportSettled(notify, t, settled),
    );
    const dispatchCtrlP = () =>
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "p", ctrlKey: true, cancelable: true }));

    // 1. 保存成功：回显落盘路径
    invoke.mockResolvedValueOnce({ saved: true, cancelled: false, path: "D:\\Reports\\BTC.pdf" });
    dispatchCtrlP();
    await vi.waitFor(() => expect(notify.success).toHaveBeenCalledTimes(1));
    expect(notify.success).toHaveBeenCalledWith("已导出到 D:\\Reports\\BTC.pdf", {
      key: "document-export",
      title: "D:\\Reports\\BTC.pdf",
      dismissAfterMs: 8_000,
    });

    // 2. 用户取消：静默无提示
    invoke.mockResolvedValueOnce({ saved: false, cancelled: true, path: null });
    dispatchCtrlP();
    await vi.waitFor(() => expect(invoke).toHaveBeenCalledTimes(2));
    await Promise.resolve();
    expect(notify.success).toHaveBeenCalledTimes(1);
    expect(notify.error).not.toHaveBeenCalled();

    // 3. 写入异常：弹出失败提示
    invoke.mockRejectedValueOnce(new Error("disk full"));
    dispatchCtrlP();
    await vi.waitFor(() => expect(notify.error).toHaveBeenCalledTimes(1));
    expect(notify.error).toHaveBeenCalledWith("PDF 导出失败，请稍后重试。", { key: "document-export" });

    unmount();
  });
});
