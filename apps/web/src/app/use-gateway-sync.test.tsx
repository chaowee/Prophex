import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useGatewaySyncRequests } from "./use-gateway-sync";

const mocks = vi.hoisted(() => ({
  watchlistRequests: [] as Array<{
    signal?: AbortSignal;
    resolve: (value: unknown) => void;
  }>,
  diagnosticsRequests: [] as Array<{
    signal?: AbortSignal;
    resolve: (value: unknown) => void;
  }>,
  loadWatchlist: vi.fn(),
  loadDiagnosticsSummary: vi.fn(),
  initializeUiPreferences: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/watchlist-client", () => ({
  loadWatchlist: mocks.loadWatchlist,
}));

vi.mock("@/ui/domains/settings/settings-client", () => ({
  loadDiagnosticsSummary: mocks.loadDiagnosticsSummary,
}));

vi.mock("@/ui/lib/ui-preferences-bootstrap", () => ({
  initializeUiPreferences: mocks.initializeUiPreferences,
}));

function configurePendingRequests() {
  mocks.watchlistRequests.length = 0;
  mocks.diagnosticsRequests.length = 0;
  mocks.loadWatchlist.mockImplementation(
    ({ signal }: { signal?: AbortSignal }) =>
      new Promise((resolve) => {
        mocks.watchlistRequests.push({ signal, resolve });
      }),
  );
  mocks.loadDiagnosticsSummary.mockImplementation(
    (_refresh: boolean, { signal }: { signal?: AbortSignal }) =>
      new Promise((resolve) => {
        mocks.diagnosticsRequests.push({ signal, resolve });
      }),
  );
}

describe("useGatewaySyncRequests", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("skips overlapping polling and lets an explicit sync replace it", async () => {
    configurePendingRequests();
    const { result } = renderHook(() => useGatewaySyncRequests());

    let first: Promise<unknown>;
    await act(async () => {
      first = result.current();
      expect(await result.current()).toBeNull();
    });
    expect(mocks.watchlistRequests).toHaveLength(1);
    expect(mocks.diagnosticsRequests).toHaveLength(1);

    let replacement: Promise<unknown>;
    await act(async () => {
      replacement = result.current({ replaceInFlight: true });
    });
    expect(mocks.watchlistRequests).toHaveLength(2);
    expect(mocks.watchlistRequests[0]?.signal?.aborted).toBe(true);

    await act(async () => {
      mocks.watchlistRequests[0]!.resolve([]);
      mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
      mocks.watchlistRequests[1]!.resolve([]);
      mocks.diagnosticsRequests[1]!.resolve({ overall_status: "ok" });
    });

    await expect(first!).resolves.toBeNull();
    await expect(replacement!).resolves.toEqual({
      watchlistResult: { status: "fulfilled", value: [] },
      diagnosticsResult: { status: "fulfilled", value: { overall_status: "ok" } },
    });
  });

  it("delivers the watchlist before the slower diagnostics answer arrives", async () => {
    configurePendingRequests();
    mocks.initializeUiPreferences.mockResolvedValue(undefined);
    const onWatchlist = vi.fn();
    const { result } = renderHook(() => useGatewaySyncRequests());

    let pending: Promise<unknown>;
    await act(async () => {
      pending = result.current({ onWatchlist, refreshPreferences: true });
    });
    await act(async () => {
      mocks.watchlistRequests[0]!.resolve([{ symbol: "BTCUSDT" }]);
      await new Promise((resolve) => setTimeout(resolve, 0));
    });

    // 诊断还没回话，本地自选已经交付：界面不必空等一次探测超时。
    expect(onWatchlist).toHaveBeenCalledWith([{ symbol: "BTCUSDT" }]);

    await act(async () => {
      mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
    });
    await expect(pending!).resolves.toMatchObject({ watchlistResult: { status: "fulfilled" } });
  });

  it("waits for preferences before delivering the first watchlist", async () => {
    configurePendingRequests();
    let finishPreferences: () => void = () => undefined;
    mocks.initializeUiPreferences.mockReturnValue(
      new Promise<void>((resolve) => {
        finishPreferences = resolve;
      }),
    );
    const onWatchlist = vi.fn();
    const { result } = renderHook(() => useGatewaySyncRequests());

    let pending: Promise<unknown>;
    await act(async () => {
      pending = result.current({ onWatchlist, refreshPreferences: true });
    });
    await act(async () => {
      mocks.watchlistRequests[0]!.resolve([{ symbol: "BTCUSDT" }]);
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    // 上次选中的交易对存在偏好里；偏好没落地之前就交付列表，会先按默认值选中一只。
    expect(onWatchlist).not.toHaveBeenCalled();

    await act(async () => {
      finishPreferences();
      mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
    });
    expect(onWatchlist).toHaveBeenCalledWith([{ symbol: "BTCUSDT" }]);
    await expect(pending!).resolves.toMatchObject({ watchlistResult: { status: "fulfilled" } });
  });

  it("refreshes interface preferences only when the caller asks for it", async () => {
    configurePendingRequests();
    mocks.initializeUiPreferences.mockResolvedValue(undefined);
    const { result } = renderHook(() => useGatewaySyncRequests());

    let withPreferences: Promise<unknown>;
    await act(async () => {
      withPreferences = result.current({ refreshPreferences: true });
    });
    expect(mocks.initializeUiPreferences).toHaveBeenCalledTimes(1);
    mocks.watchlistRequests[0]!.resolve([]);
    mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
    await expect(withPreferences!).resolves.toMatchObject({
      watchlistResult: { status: "fulfilled" },
    });

    configurePendingRequests();
    let heartbeat: Promise<unknown>;
    await act(async () => {
      heartbeat = result.current();
    });
    expect(mocks.initializeUiPreferences).toHaveBeenCalledTimes(1);
    mocks.watchlistRequests[0]!.resolve([]);
    mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
    await expect(heartbeat!).resolves.toMatchObject({
      watchlistResult: { status: "fulfilled" },
    });
  });

  it("cancels the active request when unmounted", async () => {
    configurePendingRequests();
    const { result, unmount } = renderHook(() => useGatewaySyncRequests());

    const pending = result.current();
    expect(mocks.watchlistRequests[0]?.signal?.aborted).toBe(false);
    unmount();
    expect(mocks.watchlistRequests[0]?.signal?.aborted).toBe(true);

    await act(async () => {
      mocks.watchlistRequests[0]!.resolve([]);
      mocks.diagnosticsRequests[0]!.resolve({ overall_status: "ok" });
    });
    await expect(pending).resolves.toBeNull();
  });
});
