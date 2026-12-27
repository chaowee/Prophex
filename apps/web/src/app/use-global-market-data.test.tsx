import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const actions = vi.hoisted(() => ({
  loadActiveMarketDataDownload: vi.fn(),
  loadMarketDataCoverage: vi.fn(),
  loadMarketDataDownload: vi.fn(),
  startMarketDataDownload: vi.fn(),
}));

const uiPrefActions = vi.hoisted(() => ({
  saveUiPreference: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("@/ui/domains/settings/market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/domains/settings/market-data-client")>()),
  ...actions,
}));

vi.mock("@/ui/lib/ui-preferences-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/lib/ui-preferences-client")>()),
  ...uiPrefActions,
}));

import {
  applyUiPreferencesSnapshot,
  markUiPreferencesReady,
  resetUiPreferencesStore,
} from "@/ui/lib/ui-preferences-store";
import { NotificationTestWrapper } from "@/ui/notifications/notification-test-wrapper";
import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";

import { ResearchWarmupBanner } from "@/ui/pages/research/ResearchWarmupBanner";

import { SidebarRuntime, SidebarWarmupCard } from "./app-sidebar-parts";
import { useGlobalMarketData } from "./use-global-market-data";

const flush = async () => {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
};

function coldCoverage(symbol: string): MarketDataCoverageResponse {
  return {
    symbol,
    file_bytes: null,
    timeframes: ["15m", "1h", "4h", "1d", "1w"].map((timeframe) => ({
      timeframe,
      covered_from: null,
      covered_to: null,
      missing_bars: null,
      upstream_empty_bars: null,
      earliest_known_epoch: null,
      window_depth: null,
    })),
  };
}

function makeJob(status: MarketDownloadJobResponse["status"], jobId = "dl_warm"): MarketDownloadJobResponse {
  return {
    job_id: jobId,
    status,
    created_at: "2026-12-12T00:00:00Z",
    updated_at: "2026-12-12T00:00:02Z",
    entries: [
      {
        symbol: "BTCUSDT",
        timeframe: "1d",
        status: status === "done" ? "done" : "running",
        start_epoch: 1_700_000_000_000,
        end_epoch: 1_731_536_000_000,
        covered_from: null,
        covered_to: null,
        missing_bars: status === "done" ? 0 : 365,
        fetched_bars: status === "done" ? 365 : 0,
        error: null,
      },
    ],
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  resetUiPreferencesStore();
  markUiPreferencesReady();
  applyUiPreferencesSnapshot({});
  actions.loadActiveMarketDataDownload.mockResolvedValue(null);
  actions.loadMarketDataCoverage.mockResolvedValue([coldCoverage("BTCUSDT"), coldCoverage("ETHUSDT")]);
  actions.startMarketDataDownload.mockResolvedValue(makeJob("running"));
  actions.loadMarketDataDownload.mockResolvedValue(makeJob("done"));
});

describe("useGlobalMarketData", () => {
  it("shows the cold-start strip only when market live is ready and hides it permanently once dismissed", async () => {
    const { result, rerender } = renderHook(
      ({ marketLiveReady }: { marketLiveReady: boolean }) =>
        useGlobalMarketData({
          gatewayConnected: true,
          marketLiveReady,
          watchlistSymbols: ["BTCUSDT", "ETHUSDT"],
          selectedSymbolId: "BTCUSDT",
        }),
      {
        initialProps: { marketLiveReady: false },
        wrapper: NotificationTestWrapper,
      },
    );
    await flush();

    expect(result.current.readiness.isColdWatchlist).toBe(true);
    expect(result.current.showOnboardingStrip).toBe(false);

    rerender({ marketLiveReady: true });
    expect(result.current.showOnboardingStrip).toBe(true);

    act(() => result.current.dismissOnboarding());
    await flush();
    expect(result.current.showOnboardingStrip).toBe(false);
    expect(uiPrefActions.saveUiPreference).toHaveBeenCalledWith("market_data_onboarding", { dismissed: true });
  });

  it("starts a 1-year core-timeframe warmup, polls in background, and bumps marketDataVersion on finish", async () => {
    vi.useFakeTimers();
    try {
      const { result } = renderHook(
        () =>
          useGlobalMarketData({
            gatewayConnected: true,
            marketLiveReady: true,
            watchlistSymbols: ["BTCUSDT", "ETHUSDT"],
            selectedSymbolId: "BTCUSDT",
          }),
        { wrapper: NotificationTestWrapper },
      );
      await flush();

      await act(async () => {
        await result.current.startQuickWarmup();
      });

      expect(actions.startMarketDataDownload).toHaveBeenCalledWith({
        symbols: ["BTCUSDT", "ETHUSDT"],
        timeframes: ["1h", "4h", "1d", "1w"],
        depth: { preset: "1y" },
      });
      expect(result.current.readiness.jobRunning).toBe(true);
      expect(result.current.showOnboardingStrip).toBe(false);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      await flush();

      expect(result.current.readiness.jobRunning).toBe(false);
      expect(result.current.marketDataVersion).toBe(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Sidebar & Research warmup surfaces", () => {
  it("renders sidebar bottom-rail market data states and opens the global modal on click", () => {
    const onOpen = vi.fn();
    const { rerender } = render(
      <SidebarRuntime
        gatewayConnected
        gatewayFailureReason={null}
        modelLabel="DeepSeek"
        marketData={{
          coverageChecked: true,
          isColdWatchlist: true,
          hasUnwarmedSymbols: true,
          coldCount: 2,
          jobRunning: false,
          doneSegments: 0,
          totalSegments: 0,
          runningSegment: null,
        }}
        onOpenMarketData={onOpen}
      />,
    );

    const trigger = screen.getByTestId("sidebar-market-data-trigger");
    expect(trigger.textContent).toBe("行情未预热");
    fireEvent.click(trigger);
    expect(onOpen).toHaveBeenCalledTimes(1);

    rerender(
      <SidebarRuntime
        gatewayConnected
        gatewayFailureReason={null}
        modelLabel="DeepSeek"
        marketData={{
          coverageChecked: true,
          isColdWatchlist: true,
          hasUnwarmedSymbols: true,
          coldCount: 2,
          jobRunning: true,
          doneSegments: 3,
          totalSegments: 12,
          runningSegment: { symbol: "BTCUSDT", timeframe: "4h" },
        }}
        onOpenMarketData={onOpen}
      />,
    );
    expect(screen.getByTestId("sidebar-market-data-trigger").textContent).toBe("同步中 3/12");
  });

  it("wires SidebarWarmupCard and ResearchWarmupBanner actions without modal interruption", () => {
    const onQuick = vi.fn();
    const onOpen = vi.fn();
    const onDismiss = vi.fn();
    render(
      <div>
        <SidebarWarmupCard starting={false} onQuickWarmup={onQuick} onOpenModal={onOpen} onDismiss={onDismiss} />
        <ResearchWarmupBanner
          symbol="SOLUSDT"
          marketLiveReady
          jobRunning={false}
          showGlobalColdStrip={false}
          symbolNeedsHistory
          startingQuickWarmup={false}
          onQuickWarmup={onQuick}
          onOpenMarketData={onOpen}
        />
      </div>,
    );

    fireEvent.click(screen.getByRole("button", { name: "快速预热" }));
    expect(onQuick).toHaveBeenCalledWith();
    fireEvent.click(screen.getByRole("button", { name: "暂不提示" }));
    expect(onDismiss).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "预热 SOLUSDT" }));
    expect(onQuick).toHaveBeenCalledWith(["SOLUSDT"]);
    fireEvent.click(screen.getByRole("button", { name: "行情库" }));
    expect(onOpen).toHaveBeenCalledWith({ focusSymbol: "SOLUSDT", scope: "focus" });
  });
});
