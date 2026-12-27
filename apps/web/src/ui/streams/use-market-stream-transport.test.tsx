import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import { useMarketStreamTransport } from "./use-market-stream-transport";
import { FakeSocket } from "./stream-test-utils";

const mocks = vi.hoisted(() => ({
  connections: [] as Array<{
    socket: FakeSocket;
    onEvent: (event: MarketStreamEvent) => void;
    onClosed: () => void;
  }>,
  openMarketStream: vi.fn(),
}));

vi.mock("@/ui/streams/market-stream-socket", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/streams/market-stream-socket")>()),
  openMarketStream: mocks.openMarketStream,
}));

function latest() {
  const connection = mocks.connections[mocks.connections.length - 1];
  if (!connection) throw new Error("transport did not open a connection");
  return connection;
}

const klineFrame = (close: string, eventAt = "2026-09-25T00:00:03Z"): MarketStreamEvent => ({
  type: "kline",
  symbol: "BTCUSDT",
  timeframe: "1h",
  point: { ts: "2026-09-25T00:00:00Z", open: "100", high: "103", low: "99", close, volume: "10" },
  closed: false,
  event_at: eventAt,
});

describe("useMarketStreamTransport", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    mocks.connections.length = 0;
    mocks.openMarketStream.mockReset();
    mocks.openMarketStream.mockImplementation((onEvent: (event: MarketStreamEvent) => void, onClosed: () => void) => {
      const socket = new FakeSocket();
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

  it("doubles the reconnect backoff between attempts", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));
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

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(3_999));
    expect(mocks.connections).toHaveLength(3);
    act(() => vi.advanceTimersByTime(1));
    expect(mocks.connections).toHaveLength(4);

    view.unmount();
  });

  it("resets the backoff delay when a connection opens", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(1_000));
    expect(mocks.connections).toHaveLength(2);

    act(() => latest().socket.emit("open"));
    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(999));
    expect(mocks.connections).toHaveLength(2);
    act(() => vi.advanceTimersByTime(1));
    expect(mocks.connections).toHaveLength(3);

    view.unmount();
  });

  it("caps the reconnect backoff at 15 seconds", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    const reconnect = (delay: number) => {
      act(() => latest().socket.emit("close"));
      act(() => vi.advanceTimersByTime(delay));
    };

    reconnect(1_000);
    reconnect(2_000);
    reconnect(4_000);
    reconnect(8_000);
    reconnect(15_000);
    expect(mocks.connections).toHaveLength(6);

    act(() => latest().socket.emit("close"));
    act(() => vi.advanceTimersByTime(14_000));
    expect(mocks.connections).toHaveLength(6);
    act(() => vi.advanceTimersByTime(1_000));
    expect(mocks.connections).toHaveLength(7);

    view.unmount();
  });

  it("stops reconnecting and reports auth_failed", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    act(() => {
      latest().onEvent({ type: "connection", status: "disconnected", reason: "auth_failed" });
      latest().socket.emit("close");
      vi.advanceTimersByTime(60_000);
    });

    expect(mocks.connections).toHaveLength(1);
    expect(view.result.current.status).toBe("auth_failed");

    view.unmount();
  });

  it("cancels an already scheduled reconnect when auth_failed arrives", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    act(() => latest().onClosed());
    act(() => {
      latest().onEvent({ type: "connection", status: "disconnected", reason: "auth_failed" });
      vi.advanceTimersByTime(60_000);
    });

    expect(mocks.connections).toHaveLength(1);
    expect(view.result.current.status).toBe("auth_failed");

    view.unmount();
  });

  it("reports a full-forwarder refusal and still keeps retrying", () => {
    // 与 auth_failed 的分别：那是终态（重连也不会变好），这是**暂时的**——另一个窗口关掉就有名额。
    // 但拒绝的理由不许被丢掉（那一型事件前端不认识，界面只剩一句「正在重连」）。
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    act(() => {
      latest().onEvent({ type: "connection", status: "disconnected", reason: "server_busy" });
    });
    expect(view.result.current.status).toBe("stream_full");

    act(() => {
      latest().socket.emit("close");
      vi.advanceTimersByTime(15_000);
    });
    expect(mocks.connections.length).toBeGreaterThan(1);

    view.unmount();
  });

  it("feeds the quote fan-out from K-line frames too, newest per symbol wins", () => {
    // 两条流都带现价，而且 **K 线那条快 6 倍**（实测约 0.33s vs 2s）：只认 ticker 的读数
    // 会落后主图最多 2 秒。同一标的按到达顺序覆盖，K 线帧那一条**不带** 24h 字段（它没有这个统计）。
    const onQuotes = vi.fn();
    const view = renderHook(() => useMarketStreamTransport(onQuotes, ["BTCUSDT"]));

    act(() => {
      latest().onEvent({
        type: "ticker",
        symbol: "BTCUSDT",
        price: "100",
        change_24h: "1.5",
        event_at: "2026-09-25T00:00:00Z",
      });
      vi.advanceTimersByTime(120);
    });
    expect(onQuotes).toHaveBeenLastCalledWith([
      { symbol: "BTCUSDT", price: "100", change_24h: "1.5", event_at: "2026-09-25T00:00:00Z" },
    ]);

    act(() => {
      latest().onEvent({
        type: "ticker",
        symbol: "BTCUSDT",
        price: "101",
        change_24h: "1.6",
        event_at: "2026-09-25T00:00:02Z",
      });
      latest().onEvent(klineFrame("102.5"));
      vi.advanceTimersByTime(120);
    });
    expect(onQuotes).toHaveBeenLastCalledWith([
      { symbol: "BTCUSDT", price: "102.5", change_24h: "1.6", event_at: "2026-09-25T00:00:03Z" },
    ]);

    view.unmount();
  });

  it("cancels a pending reconnect on unmount", () => {
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    act(() => latest().socket.emit("close"));
    view.unmount();
    act(() => vi.advanceTimersByTime(60_000));

    expect(mocks.connections).toHaveLength(1);
  });

  it("treats a handshake that never opens as a failed attempt ", () => {
    // 此前只挂 open/close：TCP 通而 upgrade 不回时，界面可以永远停在「正在连接」。
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));
    expect(view.result.current.status).toBe("connecting");

    // 只挂监听、不发 open。
    act(() => void vi.advanceTimersByTime(10_000));
    expect(view.result.current.status).toBe("reconnecting");

    // 退避到点后真的再试一次（第二次握手）。
    act(() => void vi.advanceTimersByTime(1_000));
    expect(mocks.connections).toHaveLength(2);
  });

  it("reports 鉴权失败 and stops retrying when the local token is missing ", () => {
    // 原因与真正的鉴权失败不同，处置逐字相同：去把本机 token 弄对再重启前端。重试不会让它好起来。
    mocks.openMarketStream.mockReturnValue(null);
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));

    expect(view.result.current.status).toBe("auth_failed");
    act(() => void vi.advanceTimersByTime(60_000));
    expect(mocks.openMarketStream).toHaveBeenCalledTimes(1);
  });

  it("re-sends the subscription instead of reloading when the gateway rejects it ", () => {
    // 网关那一支**不关连接**：连接还好着，重连是错的处置——重发那一份订阅才是出路。
    const view = renderHook(() => useMarketStreamTransport(vi.fn(), []));
    const { socket, onEvent } = latest();
    act(() => {
      void view.result.current.subscribeChart({ symbol: "BTCUSDT", timeframe: "1h", onEvent: vi.fn() });
    });
    // 先握手成功：不然后面那 60 秒里会被握手超时当成失败重试（那是上一条用例的事）。
    act(() => socket.emit("open"));

    act(() => onEvent({ type: "connection", status: "disconnected", reason: "invalid_subscription" }));
    expect(view.result.current.status).toBe("rejected");

    const sentBefore = socket.sent.length;
    act(() => view.result.current.resubscribe());
    expect(socket.sent.length).toBe(sentBefore + 1);
    expect(socket.sent.at(-1)).toContain('"type":"subscribe"');
    // 不退避重连：六十秒里没有第二条连接。
    act(() => void vi.advanceTimersByTime(60_000));
    expect(mocks.connections).toHaveLength(1);
  });
});
