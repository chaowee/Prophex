import { afterEach, describe, expect, it, vi } from "vitest";

import { BROWSER_DOWNLOAD_REVOKE_DELAY_MS, formatMiddleEllipsisPath, saveTextExport } from "./export-save";

describe("export-save", () => {
  afterEach(() => {
    delete window.__TAURI__;
    delete window.__PROPHEX_DESKTOP__;
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("uses native Tauri desktop_save_text_export when desktop IPC is available", async () => {
    const invoke = vi
      .fn()
      .mockResolvedValueOnce({ saved: true, cancelled: false, path: "E:\\Prophex\\data\\exports\\report.html" })
      .mockResolvedValueOnce({ saved: false, cancelled: true, path: null })
      .mockRejectedValueOnce(new Error("permission denied"));
    window.__TAURI__ = {
      core: { invoke: invoke as <T = unknown>(cmd: string, args?: Record<string, unknown>) => Promise<T> },
    };

    const ok = await saveTextExport({ fileName: "report.html", contents: "<html></html>", format: "html" });
    expect(invoke).toHaveBeenCalledWith("desktop_save_text_export", {
      suggestedFileName: "report.html",
      contents: "<html></html>",
      format: "html",
    });
    expect(ok).toEqual({
      saved: true,
      path: "E:\\Prophex\\data\\exports\\report.html",
      via: "desktop",
    });

    const cancelled = await saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" });
    expect(cancelled).toEqual({ saved: false, cancelled: true, path: null, via: "desktop" });

    const failed = await saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" });
    expect(failed).toEqual({ saved: false, path: null, via: "desktop", errorKind: "write_failed" });
  });

  it("maps structured desktop ErrorPayload codes instead of stringifying them", async () => {
    const invoke = vi
      .fn()
      .mockRejectedValueOnce({ code: "error.export_too_large", params: { max_mb: "48" } })
      .mockRejectedValueOnce({ code: "error.save_dialog_busy" })
      .mockRejectedValueOnce({ code: "error.save_dialog_unsupported" })
      .mockRejectedValueOnce({ code: "error.pdf_page_navigated" });
    window.__TAURI__ = {
      core: { invoke: invoke as <T = unknown>(cmd: string, args?: Record<string, unknown>) => Promise<T> },
    };

    await expect(saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" })).resolves.toEqual({
      saved: false,
      path: null,
      via: "desktop",
      errorKind: "too_large",
      maxMb: "48",
    });
    await expect(saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" })).resolves.toEqual({
      saved: false,
      path: null,
      via: "desktop",
      errorKind: "busy",
    });
    await expect(saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" })).resolves.toEqual({
      saved: false,
      path: null,
      via: "desktop",
      errorKind: "unsupported",
    });
    await expect(saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" })).resolves.toEqual({
      saved: false,
      path: null,
      via: "desktop",
      errorKind: "navigated",
    });
  });

  it("reports unsupported when flagged as desktop host without Tauri invoke", async () => {
    window.__PROPHEX_DESKTOP__ = true;
    const res = await saveTextExport({ fileName: "memo.md", contents: "# Title", format: "markdown" });
    expect(res).toEqual({ saved: false, path: null, via: "desktop", errorKind: "unsupported" });
  });

  it("falls back to browser anchor download with a 60s URL revocation window in dev", async () => {
    const createObjectURL = vi.fn(() => "blob:dev-export");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const downloads: string[] = [];
    const origCreate = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
      const node = origCreate(tag) as HTMLAnchorElement;
      if (tag === "a") {
        Object.defineProperty(node, "click", { value: () => downloads.push(node.download) });
      }
      return node;
    });

    vi.useFakeTimers();
    const res = await saveTextExport({ fileName: "report.md", contents: "# Hello", format: "markdown" });
    expect(res).toEqual({ saved: true, path: null, via: "browser" });
    expect(downloads).toEqual(["report.md"]);
    vi.advanceTimersByTime(BROWSER_DOWNLOAD_REVOKE_DELAY_MS - 1);
    expect(revokeObjectURL).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:dev-export");
  });

  it("ellipsizes overly long paths in the middle while keeping the file name visible", () => {
    const short = "E:\\Prophex\\data\\exports\\a.md";
    expect(formatMiddleEllipsisPath(short, 58)).toBe(short);
    const long =
      "C:\\Users\\Administrator\\Documents\\PortableApps\\Prophex\\data\\exports\\Prophex_PX-SR-20261212-001_BTCUSDT.html";
    const clipped = formatMiddleEllipsisPath(long, 58);
    expect(clipped.length).toBeLessThanOrEqual(58);
    expect(clipped).toContain("...");
    expect(clipped.endsWith("Prophex_PX-SR-20261212-001_BTCUSDT.html")).toBe(true);
  });
});
