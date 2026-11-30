import { act, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import { MarketStreamProvider } from "./market-stream-provider";
import { FakeSocket } from "./stream-test-utils";

const mocks = vi.hoisted(() => ({
  connections: [] as Array<{
    socket: FakeSocket;
    onEvent: (event: MarketStreamEvent) => void;
  }>,
  openMarketStream: vi.fn(),
}));

vi.mock("@/ui/streams/market-stream-socket", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/streams/market-stream-socket")>()),
  openMarketStream: mocks.openMarketStream,
}));

describe("MarketStreamProvider", () => {
  it("stops reconnecting after an auth_failed event", () => {
    vi.useFakeTimers();
    mocks.connections.length = 0;
    mocks.openMarketStream.mockImplementation((onEvent, onClosed) => {
      const socket = new FakeSocket();
      socket.addEventListener("close", onClosed);
      mocks.connections.push({ socket, onEvent });
      return socket;
    });
    const view = render(
      <MarketStreamProvider onQuotes={vi.fn()} watchlistSymbols={[]}>
        <span>workspace</span>
      </MarketStreamProvider>,
    );

    const first = mocks.connections[0]!;
    act(() => {
      first.onEvent({ type: "connection", status: "disconnected", reason: "auth_failed" });
      first.socket.emit("close");
      vi.advanceTimersByTime(60_000);
    });

    // auth_failed 后不再新建连接（无限重连被阻止）
    expect(mocks.connections).toHaveLength(1);

    view.unmount();
    vi.useRealTimers();
  });

  it("ignores delayed messages and close events from a replaced socket", () => {
    vi.useFakeTimers();
    mocks.connections.length = 0;
    mocks.openMarketStream.mockImplementation((onEvent, onClosed) => {
      const socket = new FakeSocket();
      socket.addEventListener("close", onClosed);
      mocks.connections.push({ socket, onEvent });
      return socket;
    });
    const onQuotes = vi.fn();
    const view = render(
      <MarketStreamProvider onQuotes={onQuotes} watchlistSymbols={["BTCUSDT"]}>
        <span>workspace</span>
      </MarketStreamProvider>,
    );

    const first = mocks.connections[0]!;
    act(() => {
      first.socket.emit("close");
      vi.advanceTimersByTime(1_000);
    });
    expect(mocks.connections).toHaveLength(2);

    act(() => {
      first.onEvent({
        type: "ticker",
        symbol: "BTCUSDT",
        price: "100",
        change_24h: "1",
        event_at: "2026-08-05T00:00:00Z",
      });
      vi.advanceTimersByTime(120);
      first.socket.emit("close");
      vi.advanceTimersByTime(15_000);
    });
    expect(onQuotes).not.toHaveBeenCalled();
    expect(mocks.connections).toHaveLength(2);

    view.unmount();
    vi.useRealTimers();
  });
});
