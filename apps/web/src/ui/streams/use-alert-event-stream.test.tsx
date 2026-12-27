import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import type { AlertStreamEvent, AlertStreamStatus } from "@/ui/lib/market-contracts";
import { useAlertEventTransport } from "./use-alert-event-stream";

const mocks = vi.hoisted(() => ({
  connections: [] as Array<{
    socket: FakeAlertSocket;
    onEvent: (event: AlertStreamEvent) => void;
    onClosed: () => void;
  }>,
  openAlertStream: vi.fn(),
}));

vi.mock("@/ui/streams/alert-stream-socket", () => ({
  openAlertStream: mocks.openAlertStream,
}));

class FakeAlertSocket {
  private readonly listeners = new Map<string, Array<() => void>>();

  addEventListener(type: string, listener: () => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close() {
    this.emit("close");
  }

  emit(type: string) {
    this.listeners.get(type)?.forEach((listener) => listener());
  }
}

function latest() {
  const connection = mocks.connections[mocks.connections.length - 1];
  if (!connection) throw new Error("alert transport did not open a connection");
  return connection;
}

function alertItem(id = "alt_1"): PriceAlertItem {
  return {
    alert_id: id,
    symbol: "BTCUSDT",
    timeframe: "1h",
    source_kind: "manual",
    asset_id: null,
    report_id: null,
    plan_id: null,
    target_role: null,
    label: "breakout",
    trigger_mode: "touch",
    condition: "cross_up",
    price_low: "100",
    price_high: "100",
    status: "triggered",
    acknowledged: false,
    last_seen_price: null,
    triggered_price: "101",
    triggered_at: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  } as PriceAlertItem;
}

describe("useAlertEventTransport", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mocks.connections.length = 0;
    mocks.openAlertStream.mockReset();
    mocks.openAlertStream.mockImplementation((onEvent: (event: AlertStreamEvent) => void, onClosed: () => void) => {
      const socket = new FakeAlertSocket();
      socket.addEventListener("close", onClosed);
      mocks.connections.push({ socket, onEvent, onClosed });
      return socket;
    });
  });

  afterEach(() => {
    window.dispatchEvent(new Event("prophex:test-reset"));
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    vi.useRealTimers();
  });

  it("forwards alert_triggered frames to the callback", () => {
    const onAlert = vi.fn();
    const view = renderHook(() => useAlertEventTransport(onAlert));

    act(() => {
      latest().onEvent({ type: "alert_triggered", alert: alertItem(), event_at: "2026-01-01T00:00:00Z" });
      latest().onEvent({ type: "connection", status: "connected" });
    });
    expect(onAlert).toHaveBeenCalledTimes(1);
    expect(onAlert.mock.calls[0]?.[0]?.alert_id).toBe("alt_1");
    view.unmount();
  });

  it("reconnects with exponential backoff after close", () => {
    const view = renderHook(() => useAlertEventTransport(vi.fn()));
    expect(mocks.connections).toHaveLength(1);

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(999));
    expect(mocks.connections).toHaveLength(1);
    act(() => vi.advanceTimersByTime(1));
    expect(mocks.connections).toHaveLength(2);

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(1_999));
    expect(mocks.connections).toHaveLength(2);
    act(() => vi.advanceTimersByTime(1));
    expect(mocks.connections).toHaveLength(3);
    view.unmount();
  });

  it("stops reconnecting on auth_failed, reports it, and cancels timers on unmount", () => {
    const statuses: AlertStreamStatus[] = [];
    const view = renderHook(() =>
      useAlertEventTransport(vi.fn(), { onStatusChange: (status) => statuses.push(status) }),
    );
    act(() => {
      latest().onEvent({ type: "connection", status: "disconnected", reason: "auth_failed" });
      latest().socket.emit("close");
      vi.advanceTimersByTime(60_000);
    });
    expect(mocks.connections).toHaveLength(1);
    expect(statuses).toContain("auth_failed");

    act(() => latest().socket.emit("close"));
    view.unmount();
    act(() => vi.advanceTimersByTime(60_000));
    expect(mocks.connections).toHaveLength(1);
  });

  it("reports auth_failed when the local token cannot open the socket", () => {
    mocks.openAlertStream.mockReturnValue(null);
    const statuses: AlertStreamStatus[] = [];
    const view = renderHook(() =>
      useAlertEventTransport(vi.fn(), { onStatusChange: (status) => statuses.push(status) }),
    );
    expect(statuses).toEqual(["auth_failed"]);
    view.unmount();
  });

  it("reports connected and marks a later socket open as a reconnect", () => {
    const statuses: AlertStreamStatus[] = [];
    const opens: boolean[] = [];
    const view = renderHook(() =>
      useAlertEventTransport(vi.fn(), {
        onStatusChange: (status) => statuses.push(status),
        onOpen: (reconnected) => opens.push(reconnected),
      }),
    );
    act(() => latest().socket.emit("open"));
    expect(opens).toEqual([false]);
    expect(statuses).toContain("connected");

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(1_000));
    act(() => latest().socket.emit("open"));
    expect(opens).toEqual([false, true]);
    expect(statuses.at(-1)).toBe("connected");
    view.unmount();
  });

  it("reports server_busy while keeping automatic reconnects alive", () => {
    const statuses: AlertStreamStatus[] = [];
    const view = renderHook(() =>
      useAlertEventTransport(vi.fn(), { onStatusChange: (status) => statuses.push(status) }),
    );
    act(() => {
      latest().onEvent({ type: "connection", status: "disconnected", reason: "server_busy" });
      latest().socket.emit("close");
    });
    expect(statuses).toContain("server_busy");
    act(() => vi.advanceTimersByTime(1_000));
    expect(mocks.connections).toHaveLength(2);
    view.unmount();
  });
});
