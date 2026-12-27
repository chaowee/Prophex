import { afterEach, describe, expect, it, vi } from "vitest";

import { createPollScheduler, GATEWAY_STATUS_EVENT, type PollScheduler } from "@/ui/lib/use-polling";

import { scheduleStreamReconnect } from "./chat-stream-controllers";

function publishGatewayOnline(online: boolean): void {
  window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: online }));
}

describe("scheduleStreamReconnect", () => {
  let scheduler: PollScheduler | null = null;

  afterEach(() => {
    scheduler?.cancelAll();
    scheduler = null;
    publishGatewayOnline(true);
    window.dispatchEvent(new Event("prophex:test-reset"));
    vi.useRealTimers();
  });

  it("keeps the 500ms/1s/2s reconnect ladder and stalls after three attempts", () => {
    vi.useFakeTimers();
    scheduler = createPollScheduler();
    const reconnectAttemptsRef = { current: 0 };
    const reconnectTimerRef: { current: (() => void) | null } = { current: null };
    const reload = vi.fn().mockResolvedValue(undefined);
    const setStreamStatus = vi.fn();
    const schedule = () =>
      scheduleStreamReconnect({
        sessionId: "chat_1",
        epoch: 3,
        isCurrent: () => true,
        reconnectAttemptsRef,
        reconnectTimerRef,
        scheduler: scheduler as PollScheduler,
        setStreamStatus,
        reload,
      });

    schedule();
    vi.advanceTimersByTime(499);
    expect(reload).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(reload).toHaveBeenCalledWith("chat_1", 3);

    schedule();
    vi.advanceTimersByTime(999);
    expect(reload).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1);
    expect(reload).toHaveBeenCalledTimes(2);

    schedule();
    vi.advanceTimersByTime(1_999);
    expect(reload).toHaveBeenCalledTimes(2);
    vi.advanceTimersByTime(1);
    expect(reload).toHaveBeenCalledTimes(3);

    schedule();
    expect(setStreamStatus).toHaveBeenCalledWith("stalled");
    expect(reload).toHaveBeenCalledTimes(3);
  });

  it("pauses a pending reconnect while the gateway is offline and resumes on recovery", () => {
    vi.useFakeTimers();
    scheduler = createPollScheduler();
    const reconnectAttemptsRef = { current: 0 };
    const reconnectTimerRef: { current: (() => void) | null } = { current: null };
    const reload = vi.fn().mockResolvedValue(undefined);
    scheduleStreamReconnect({
      sessionId: "chat_2",
      epoch: 1,
      isCurrent: () => true,
      reconnectAttemptsRef,
      reconnectTimerRef,
      scheduler,
      setStreamStatus: vi.fn(),
      reload,
    });

    publishGatewayOnline(false);
    vi.advanceTimersByTime(5_000);
    expect(reload).not.toHaveBeenCalled();

    publishGatewayOnline(true);
    expect(reload).toHaveBeenCalledWith("chat_2", 1);
  });
});
