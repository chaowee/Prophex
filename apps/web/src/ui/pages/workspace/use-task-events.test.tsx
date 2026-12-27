import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MAX_TASK_EVENTS, useTaskEvents } from "./use-task-events";
import type { RuntimeEventResponse } from "@/ui/domains/workspace/task-client";

function event(seq: number): RuntimeEventResponse {
  return {
    seq,
    event_type: "stage_completed",
    task_id: "t1",
    session_id: "s1",
    created_at: "2026-08-13T00:00:00Z",
    payload: { stage_id: "technical" },
  };
}

describe("useTaskEvents", () => {
  it("把读到的事件按 seq 增量累积，并只留最后 MAX_TASK_EVENTS 条", () => {
    const { result } = renderHook(() => useTaskEvents());

    act(() => result.current.absorb(Array.from({ length: MAX_TASK_EVENTS + 20 }, (_, i) => event(i + 1))));

    expect(result.current.taskEvents).toHaveLength(MAX_TASK_EVENTS);
    expect(result.current.taskEvents[0]?.seq).toBe(21);
    // 下一次拉取从这个 seq 之后开始（轮询在闭包里读它）。
    expect(result.current.sinceSeqRef.current).toBe(MAX_TASK_EVENTS + 20);
  });

  it("「这次没读到」与「读到了，确实没有新事件」是两格", () => {
    const { result } = renderHook(() => useTaskEvents());

    act(() => result.current.markUnavailable());
    expect(result.current.taskEventsUnavailable).toBe(true);

    // 一次成功的空回答是一个结论：它把失败旗标清掉。
    act(() => result.current.absorb([]));
    expect(result.current.taskEventsUnavailable).toBe(false);
    expect(result.current.taskEvents).toEqual([]);
  });

  it("切到另一个任务时三样一起清掉，旧任务的旗标不许跟过去", () => {
    const { result } = renderHook(() => useTaskEvents());
    act(() => {
      result.current.absorb([event(7)]);
      result.current.markUnavailable();
    });

    act(() => result.current.resetForTask());

    expect(result.current.taskEvents).toEqual([]);
    expect(result.current.taskEventsUnavailable).toBe(false);
    expect(result.current.sinceSeqRef.current).toBe(0);
  });

  it("deduplicates overlapping or repeated seq batches strictly without double-appending", () => {
    const { result } = renderHook(() => useTaskEvents());
    act(() => {
      result.current.absorb([event(1), event(2), event(2)]);
    });
    act(() => {
      result.current.absorb([event(1), event(2), event(3)]);
    });
    expect(result.current.taskEvents.map((item) => item.seq)).toEqual([1, 2, 3]);
    expect(result.current.sinceSeqRef.current).toBe(3);
  });
});
