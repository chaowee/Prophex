import { useCallback, useRef, useState } from "react";
import type { RuntimeEventResponse } from "@/ui/domains/workspace/task-client";

/** 过程事件只在内存里留最后这么多条（视图再只渲染其中最后几条）。 */
export const MAX_TASK_EVENTS = 50;

/**
 * 一个任务的**过程事件**累积：增量拉取（`sinceSeq`）、去重上限、切任务时清空，
 * 以及"这一次没读到"那个独立旗标。
 *
 * 拉取仍由调用方那个唯一的轮询循环发起（不给同一件事开第二个定时器）；这里只管状态形状。
 * 「读失败」与「读到了，确实没有事件」必须分开——把失败写成"暂无"是在替网关下结论（§2）。
 */
export function useTaskEvents() {
  const [taskEvents, setTaskEvents] = useState<RuntimeEventResponse[]>([]);
  const [unavailable, setUnavailable] = useState(false);
  const lastSeqRef = useRef(0);

  const resetForTask = useCallback(() => {
    setTaskEvents([]);
    setUnavailable(false);
    lastSeqRef.current = 0;
  }, []);

  /** 一次成功的读取：空列表也是结论（"读到了，这次没有新事件"），它把失败旗标清掉；新事件按 seq 严格单调去重。 */
  const absorb = useCallback((items: RuntimeEventResponse[]) => {
    setUnavailable(false);
    if (items.length === 0) return;
    const seenInBatch = new Set<number>();
    const fresh: RuntimeEventResponse[] = [];
    let maxSeq = lastSeqRef.current;
    for (const item of items) {
      if (item.seq <= lastSeqRef.current || seenInBatch.has(item.seq)) continue;
      seenInBatch.add(item.seq);
      fresh.push(item);
      if (item.seq > maxSeq) maxSeq = item.seq;
    }
    if (fresh.length === 0) return;
    lastSeqRef.current = maxSeq;
    setTaskEvents((current) => {
      const existingSeqs = new Set(current.map((entry) => entry.seq));
      const deduped = fresh.filter((entry) => !existingSeqs.has(entry.seq));
      return deduped.length === 0 ? current : [...current, ...deduped].slice(-MAX_TASK_EVENTS);
    });
  }, []);

  const markUnavailable = useCallback(() => setUnavailable(true), []);

  return {
    taskEvents,
    taskEventsUnavailable: unavailable,
    // 轮询在 interval 闭包里读它，所以给**引用**而不是每次渲染的快照值。
    sinceSeqRef: lastSeqRef,
    resetForTask,
    absorb,
    markUnavailable,
  };
}
