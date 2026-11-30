import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const warn = vi.fn();

vi.mock("@/ui/lib/logger", () => ({ logger: { warn } }));

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  listeners = new Map<string, Array<(event: { data: string }) => void>>();

  constructor(
    readonly url: string,
    readonly protocols: string[],
  ) {
    FakeWebSocket.instances.push(this);
  }

  addEventListener(type: string, listener: (event: { data: string }) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  emitMessage(data: string) {
    this.listeners.get("message")?.forEach((listener) => listener({ data }));
  }
}

const realWebSocket = globalThis.WebSocket;

beforeEach(() => {
  FakeWebSocket.instances = [];
  warn.mockClear();
  delete window.__PROPHEX_CONFIG__;
  vi.stubEnv("VITE_PROPHEX_LOCAL_TOKEN", "test-token");
  globalThis.WebSocket = FakeWebSocket as unknown as typeof WebSocket;
});

afterEach(() => {
  delete window.__PROPHEX_CONFIG__;
  globalThis.WebSocket = realWebSocket;
  vi.unstubAllEnvs();
});

async function open() {
  const { openMarketStream } = await import("./market-stream-socket");
  const onEvent = vi.fn();
  const socket = openMarketStream(onEvent, vi.fn());
  return { socket: socket as unknown as FakeWebSocket, onEvent };
}

describe("openMarketStream message handling", () => {
  it("hands a well-formed message to the subscriber without warning", async () => {
    const { socket, onEvent } = await open();
    socket.emitMessage(JSON.stringify({ type: "ticker", symbol: "btcusdt", price: "1", change_24h: "0" }));
    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(warn).not.toHaveBeenCalled();
  });

  it("warns about an unparseable message instead of dropping it silently", async () => {
    const { socket, onEvent } = await open();
    socket.emitMessage("{not json");
    expect(onEvent).not.toHaveBeenCalled();
    expect(warn).toHaveBeenCalledWith("market stream message ignored: unparseable", {
      bytes: 9,
      error: expect.any(String),
    });
  });

  it("warns about a message that parses but carries no type", async () => {
    const { socket, onEvent } = await open();
    socket.emitMessage('{"heartbeat":true}');
    expect(onEvent).not.toHaveBeenCalled();
    expect(warn).toHaveBeenCalledWith("market stream message ignored: no type field", { bytes: 18 });
  });

  it("opens the socket with the gateway token as subprotocol", async () => {
    const { socket } = await open();
    expect(socket.protocols).toEqual(["prophex-v1", "test-token"]);
    expect(socket.url).toContain("/api/v1/market/stream");
  });

  it("returns null without a token, which is the shape a build without the env gets", async () => {
    vi.stubEnv("VITE_PROPHEX_LOCAL_TOKEN", "");
    const { openMarketStream } = await import("./market-stream-socket");
    expect(openMarketStream(vi.fn(), vi.fn())).toBeNull();
  });

  it("opens the socket from runtime config even when the build had no token", async () => {
    vi.stubEnv("VITE_PROPHEX_LOCAL_TOKEN", "");
    window.__PROPHEX_CONFIG__ = {
      localToken: "runtime-token",
      gatewayOrigin: "http://runtime.test",
    };
    const { socket } = await open();
    expect(socket.protocols).toEqual(["prophex-v1", "runtime-token"]);
    expect(socket.url).toBe("ws://runtime.test/api/v1/market/stream");
  });
});
