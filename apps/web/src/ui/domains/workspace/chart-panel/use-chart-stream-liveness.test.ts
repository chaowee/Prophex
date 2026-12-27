import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GATEWAY_STATUS_EVENT } from "@/ui/lib/use-polling";

import { useChartStreamLiveness } from "./use-chart-stream-liveness";

const BASE = "2026-08-15T00:00:00Z";
const FIVE_SECONDS_AGO = "2026-08-14T23:59:55Z";
const TEN_SECONDS_AGO = "2026-08-14T23:59:50Z";

describe("useChartStreamLiveness", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("keeps a single interval across stream events while the timestamp still ages into stale", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const setIntervalSpy = vi.spyOn(window, "setInterval");
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    const { result, rerender } = renderHook(
      ({ at }) => useChartStreamLiveness({ streamConnected: true, streamLastEventAt: at }),
      { initialProps: { at: BASE } },
    );
    expect(setIntervalSpy).toHaveBeenCalledTimes(1);

    // 三笔推送（时间戳跟挂钟一起往前走）：effect 会因依赖变化重跑，但定时器只该有一个。
    for (const seconds of [1, 2, 3]) {
      act(() => {
        vi.advanceTimersByTime(1_000);
      });
      rerender({ at: new Date(Date.parse(BASE) + seconds * 1_000).toISOString() });
      expect(result.current.streamIsStale).toBe(false);
    }
    expect(setIntervalSpy).toHaveBeenCalledTimes(1);
    expect(clearIntervalSpy).not.toHaveBeenCalled();

    // 推送停下 6s（超出 5s 阈值）：仍由那一个定时器把状态翻成延迟。
    act(() => {
      vi.advanceTimersByTime(6_000);
    });
    expect(result.current.streamIsStale).toBe(true);
    expect(result.current.streamDelaySeconds).toBeGreaterThanOrEqual(6);
    expect(setIntervalSpy).toHaveBeenCalledTimes(1);
  });

  it("stays fresh while events arrive within the threshold", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result } = renderHook(() => useChartStreamLiveness({ streamConnected: true, streamLastEventAt: BASE }));

    expect(result.current.streamIsStale).toBe(false);
    expect(result.current.streamDelaySeconds).toBe(0);
    expect(result.current.chartStalledSeconds).toBeNull();
  });

  it("says the chart is not advancing when frames keep arriving but nothing lands ", () => {
    // 帧到了、图却没前进：窗口落后而自愈被冷却挡住时就是这一格——以前三处读数会一起说「实时」。
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result } = renderHook(() =>
      useChartStreamLiveness({ chartAdvancedAt: TEN_SECONDS_AGO, streamConnected: true, streamLastEventAt: BASE }),
    );

    expect(result.current.chartStalledSeconds).toBe(10);
    // 帧也停了就不是"卡住"而是"安静"：那一档由 streamIsStale 说，不叠着报。
    const quiet = renderHook(() =>
      useChartStreamLiveness({
        chartAdvancedAt: TEN_SECONDS_AGO,
        streamConnected: true,
        streamLastEventAt: TEN_SECONDS_AGO,
      }),
    );
    expect(quiet.result.current.streamIsStale).toBe(true);
    expect(quiet.result.current.chartStalledSeconds).toBeNull();
    // 还没进过数据（首屏还在加载）同样不下这个结论。
    const loading = renderHook(() =>
      useChartStreamLiveness({ chartAdvancedAt: null, streamConnected: true, streamLastEventAt: BASE }),
    );
    expect(loading.result.current.chartStalledSeconds).toBeNull();
  });

  it("does not announce a new push when the timestamp is merely cleared", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result, rerender } = renderHook(
      ({ at }) => useChartStreamLiveness({ streamConnected: true, streamLastEventAt: at }),
      { initialProps: { at: TEN_SECONDS_AGO as string | null } },
    );
    // 先真的进入延迟态（换票前那一屏确实安静了 10s）。
    expect(result.current.streamIsStale).toBe(true);

    // 换交易对/换周期把时间戳清空：`streamIsStale` 随之变 false，但本交易对一条推送都还没到过。
    rerender({ at: null });

    expect(result.current.recoveredMessage).toBeNull();

    // 反方向：真正来了新推送仍然要播那一句，否则这条判据只是把播报关掉。
    rerender({ at: BASE });
    expect(result.current.recoveredMessage).toBe("已收到新的实时推送");
  });

  it("marks the stream stale after the 5s threshold and reports the delay", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result } = renderHook(() =>
      useChartStreamLiveness({ streamConnected: true, streamLastEventAt: TEN_SECONDS_AGO }),
    );

    expect(result.current.streamIsStale).toBe(true);
    expect(result.current.streamDelaySeconds).toBeGreaterThanOrEqual(10);

    act(() => {
      vi.advanceTimersByTime(1_000);
    });
    expect(result.current.streamDelaySeconds).toBeGreaterThanOrEqual(11);
  });

  it("never reports stale while the stream is not connected, and does not re-render on a clock nobody reads", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    let renders = 0;
    const { result } = renderHook(() => {
      renders += 1;
      return useChartStreamLiveness({ streamConnected: false, streamLastEventAt: TEN_SECONDS_AGO });
    });

    expect(result.current.streamIsStale).toBe(false);

    // 以前这三秒在白白重渲染：`sync` 不看模式，每秒把 clockMs 推进一次，
    // 而 `streamIsStale` 因为文案不是"实时流"永远是 false——徽章看不见，渲染却一直在付。
    act(() => {
      vi.advanceTimersByTime(3_000);
    });
    expect(renders).toBe(1);
  });

  it("does not announce recovery when the workspace leaves the live stream", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result, rerender } = renderHook(
      ({ connected, at }) => useChartStreamLiveness({ streamConnected: connected, streamLastEventAt: at }),
      { initialProps: { connected: true, at: TEN_SECONDS_AGO } },
    );
    expect(result.current.streamIsStale).toBe(true);

    // 掉到 REST 补洞：`streamIsStale` 也变 false，但那不是"恢复实时"，播一句就是假消息。
    rerender({ connected: false, at: TEN_SECONDS_AGO });
    expect(result.current.recoveredMessage).toBeNull();
  });

  it("announces recovery once and clears it after two seconds", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    const { result, rerender } = renderHook(
      ({ at }) => useChartStreamLiveness({ streamConnected: true, streamLastEventAt: at }),
      { initialProps: { at: FIVE_SECONDS_AGO } },
    );
    // 5s 前恰好位于阈值边界内（5000 > 5000 为 false），推进 1s 跨越阈值。
    act(() => {
      vi.advanceTimersByTime(1_000);
    });
    expect(result.current.streamIsStale).toBe(true);

    rerender({ at: BASE });
    expect(result.current.recoveredMessage).toBe("已收到新的实时推送");

    act(() => {
      vi.advanceTimersByTime(2_000);
    });
    expect(result.current.recoveredMessage).toBeNull();
  });

  it("keeps its local clock ticking while the gateway is offline", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: false }));
    try {
      const { result, unmount } = renderHook(() =>
        useChartStreamLiveness({ streamConnected: true, streamLastEventAt: TEN_SECONDS_AGO }),
      );
      expect(result.current.streamDelaySeconds).toBeGreaterThanOrEqual(10);

      act(() => {
        vi.advanceTimersByTime(2_000);
      });
      expect(result.current.streamDelaySeconds).toBeGreaterThanOrEqual(12);
      unmount();
    } finally {
      window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: true }));
    }
  });
});
