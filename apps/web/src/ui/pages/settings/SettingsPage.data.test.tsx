import { act, fireEvent, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "@/ui/lib/i18n/en-copy";
import { setCurrentUiLanguage, UiLanguageProvider } from "@/ui/lib/i18n/ui-language";
import { renderWithNotifications } from "@/ui/notifications/notification-test-helper";
import { expectNoCjk } from "@/ui/testing/i18n-test-helper";
import {
  clientActions as actions,
  marketDataActions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

vi.mock("./market-data-client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./market-data-client")>();
  const { marketDataActions: mdActions } = await import("./settings-page-test-harness");
  return {
    ...actual,
    ...mdActions,
    startMarketDataDownload: vi.fn(),
    loadMarketDataDownload: vi.fn(),
    cancelMarketDataDownload: vi.fn(),
  };
});

import * as marketDataClient from "./market-data-client";
import { SettingsPage } from "./SettingsPage";
import { makeSettings } from "./settings-response-test-helper";
import { useMarketDataDownload } from "./use-market-data-download";

describe("SettingsPage · 数据与下载轮询韧性", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
    marketDataActions.loadMarketDataCoverage.mockResolvedValue([]);
    marketDataActions.loadActiveMarketDataDownload.mockResolvedValue(null);
  });

  afterEach(() => {
    setCurrentUiLanguage("zh-CN");
  });

  it("displays the local state directory, copies it on click, and shows SQLite integrity status in zh-CN", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "ok",
      updated_at: "2026-08-01T00:00:00Z",
      checks: [
        {
          check_id: "database_storage",
          status: "ok",
          detail: "SQLite 业务库读写与完整性自检通过。",
        },
      ],
    });

    renderWithNotifications(<SettingsPage activeSection="data" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "数据" });
    await waitFor(() => expect(actions.loadRuntimeStatus).toHaveBeenCalled());

    const stateDirRow = screen.getByText("本机状态目录").closest(".settings-action-row") as HTMLElement;
    expect(stateDirRow.textContent).toContain("D:\\Prophex\\.runtime\\local-state");

    fireEvent.click(within(stateDirRow).getByRole("button", { name: "复制路径" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("D:\\Prophex\\.runtime\\local-state"));
    expect(within(stateDirRow).getByRole("button", { name: "已复制" })).toBeTruthy();

    const integrityRow = screen.getByText("业务库完整性").closest(".settings-action-row") as HTMLElement;
    expect(within(integrityRow).getByText("正常")).toBeTruthy();
  });

  it("renders local state directory and failed SQLite integrity status accurately in English", async () => {
    const enSettings = makeSettings();
    enSettings.system.language = "en-US";
    stubCoreActions(enSettings);
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "fail",
      updated_at: "2026-08-01T00:00:00Z",
      checks: [
        {
          check_id: "database_storage",
          status: "fail",
          detail: "SQLite integrity_check reported corruption.",
        },
      ],
    });

    const { container } = renderWithNotifications(
      <UiLanguageProvider initialLanguage="en-US">
        <SettingsPage activeSection="data" onRuntimeSync={vi.fn()} />
      </UiLanguageProvider>,
    );
    await screen.findByRole("heading", { name: "Data" });
    await waitFor(() => expect(actions.loadRuntimeStatus).toHaveBeenCalled());

    expect(screen.getByText("Local state directory")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy path" })).toBeTruthy();
    const integrityRow = screen.getByText("Business database integrity").closest(".settings-action-row") as HTMLElement;
    expect(within(integrityRow).getByText("Issue detected")).toBeTruthy();
    expect(integrityRow.textContent).toContain("SQLite integrity_check reported corruption.");
    expectNoCjk(container);
  });

  it("keeps polling a running market data download across a transient network error until completion", async () => {
    vi.useFakeTimers();
    try {
      marketDataActions.loadMarketDataCoverage.mockResolvedValue([
        {
          symbol: "BTCUSDT",
          file_bytes: 1024,
          timeframes: [
            {
              timeframe: "1h",
              covered_from: 1_700_000_000_000,
              covered_to: 1_700_360_000_000,
              missing_bars: 0,
              earliest_known_epoch: null,
              window_depth: null,
            },
          ],
        },
      ]);
      vi.mocked(marketDataClient.startMarketDataDownload).mockResolvedValue({
        job_id: "dl_resilient",
        status: "running",
        entries: [],
        created_at: "2026-08-01T00:00:00Z",
        updated_at: "2026-08-01T00:00:00Z",
      });
      vi.mocked(marketDataClient.loadMarketDataDownload)
        .mockRejectedValueOnce(new Error("transient network glitch"))
        .mockResolvedValueOnce({
          job_id: "dl_resilient",
          status: "done",
          entries: [],
          created_at: "2026-08-01T00:00:00Z",
          updated_at: "2026-08-01T00:00:04Z",
        });

      const { result } = renderHook(() => useMarketDataDownload({ open: true }));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      act(() => result.current.selectDepth("1y"));
      await act(async () => {
        await result.current.start();
      });
      expect(result.current.job?.status).toBe("running");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(result.current.syncError).not.toBeNull();
      expect(result.current.job?.status).toBe("running");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(result.current.syncError).toBeNull();
      expect(result.current.job?.status).toBe("done");
    } finally {
      vi.useRealTimers();
    }
  });
});
