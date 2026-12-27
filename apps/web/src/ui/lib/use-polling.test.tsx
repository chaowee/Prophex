import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GATEWAY_STATUS_EVENT, useBackoffJobPoller, usePollScheduler, useVisibilityIntervalPoll } from "./use-polling";

function setVisibilityState(state: DocumentVisibilityState): void {
  Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
}

function publishGatewayOnline(online: boolean | null): void {
  window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: online }));
}

async function flushMicrotasks(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe("shared polling scheduler", () => {
  afterEach(() => {
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    window.dispatchEvent(new Event("prophex:test-reset"));
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("cancels interval and timeout tasks through their handles and on unmount", () => {
    vi.useFakeTimers();
    const { result, unmount } = renderHook(() => usePollScheduler());
    const intervalCallback = vi.fn();
    const timeoutCallback = vi.fn();

    let cancelInterval: (() => void) | null = null;
    act(() => {
      cancelInterval = result.current.scheduleInterval(intervalCallback, 1_000);
    });
    const cancelTimeout = result.current.scheduleTimeout(timeoutCallback, 500);

    act(() => vi.advanceTimersByTime(2_000));
    expect(intervalCallback).toHaveBeenCalledTimes(2);
    expect(timeoutCallback).toHaveBeenCalledTimes(1);

    act(() => {
      cancelInterval?.();
      cancelTimeout();
    });
    act(() => vi.advanceTimersByTime(5_000));
    expect(intervalCallback).toHaveBeenCalledTimes(2);
    expect(timeoutCallback).toHaveBeenCalledTimes(1);

    const afterUnmount = vi.fn();
    act(() => {
      result.current.scheduleInterval(afterUnmount, 250);
    });
    act(() => vi.advanceTimersByTime(500));
    expect(afterUnmount).toHaveBeenCalledTimes(2);

    unmount();
    act(() => vi.advanceTimersByTime(5_000));
    expect(afterUnmount).toHaveBeenCalledTimes(2);
  });

  it("walks the configured backoff ladder and resets after a successful poll", async () => {
    vi.useFakeTimers();
    const fetchJob = vi
      .fn()
      .mockRejectedValueOnce(new Error("transient"))
      .mockRejectedValueOnce(new Error("transient"))
      .mockResolvedValueOnce({ id: "job-1", terminal: false })
      .mockResolvedValueOnce({ id: "job-1", terminal: true });
    const onUpdate = vi.fn();
    const onTerminal = vi.fn();
    const { result, unmount } = renderHook(() =>
      useBackoffJobPoller({
        backoffMs: [1_000, 2_000, 4_000],
        fetchJob,
        isTerminal: (job: { terminal: boolean }) => job.terminal,
        onUpdate,
        onTerminal,
        onNotFound: vi.fn(),
      }),
    );

    act(() => result.current.startPolling("job-1"));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(999);
    });
    expect(fetchJob).toHaveBeenCalledTimes(0);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(fetchJob).toHaveBeenCalledTimes(1);

    // 第一次错误后退避到 2s，而不是继续按首档 1s 重试。
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_999);
    });
    expect(fetchJob).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(fetchJob).toHaveBeenCalledTimes(2);

    // 第二次错误后退避到 4s。
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_999);
    });
    expect(fetchJob).toHaveBeenCalledTimes(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(fetchJob).toHaveBeenCalledTimes(3);
    expect(onUpdate).toHaveBeenCalledWith({ id: "job-1", terminal: false });

    // 成功一次后退避档位归零，下一次回到 1s。
    await act(async () => {
      await vi.advanceTimersByTimeAsync(999);
    });
    expect(fetchJob).toHaveBeenCalledTimes(3);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(fetchJob).toHaveBeenCalledTimes(4);
    expect(onTerminal).toHaveBeenCalledWith({ id: "job-1", terminal: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(fetchJob).toHaveBeenCalledTimes(4);
    unmount();
  });

  it("pauses on hidden visibility and resumes with an immediate poll", async () => {
    vi.useFakeTimers();
    setVisibilityState("hidden");
    const poll = vi.fn();
    const { unmount } = renderHook(() => useVisibilityIntervalPoll({ active: true, intervalMs: 1_000, poll }));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    await flushMicrotasks();
    expect(poll).not.toHaveBeenCalled();

    act(() => setVisibilityState("visible"));
    await flushMicrotasks();
    expect(poll).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    await flushMicrotasks();
    expect(poll).toHaveBeenCalledTimes(2);

    act(() => setVisibilityState("hidden"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    await flushMicrotasks();
    expect(poll).toHaveBeenCalledTimes(2);

    act(() => setVisibilityState("visible"));
    await flushMicrotasks();
    expect(poll).toHaveBeenCalledTimes(3);
    unmount();
  });

  it("pauses gateway-dependent timers offline while local timers keep running", async () => {
    vi.useFakeTimers();
    const { result, unmount } = renderHook(() => usePollScheduler());
    const remotePoll = vi.fn();
    const localClock = vi.fn();
    const remoteTimeout = vi.fn();

    act(() => {
      result.current.scheduleInterval(remotePoll, 1_000, {
        pauseWhenHidden: true,
        pauseWhenGatewayOffline: true,
      });
      result.current.scheduleInterval(localClock, 1_000, {
        pauseWhenHidden: true,
        pauseWhenGatewayOffline: false,
      });
    });

    act(() => publishGatewayOnline(false));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    expect(remotePoll).not.toHaveBeenCalled();
    expect(localClock).toHaveBeenCalledTimes(3);

    act(() => publishGatewayOnline(true));
    expect(remotePoll).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(remotePoll).toHaveBeenCalledTimes(2);
    expect(localClock).toHaveBeenCalledTimes(4);

    const cancelTimeout = result.current.scheduleTimeout(remoteTimeout, 1_000);
    act(() => publishGatewayOnline(false));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    expect(remoteTimeout).not.toHaveBeenCalled();
    act(() => publishGatewayOnline(true));
    expect(remoteTimeout).toHaveBeenCalledTimes(1);
    cancelTimeout();
    unmount();
  });
});
