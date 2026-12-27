import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { ChartAssetSaveState } from "@/ui/domains/workspace/chart-panel/chart-types";
import { isPreferenceKey, type ChartAssetSession, type QueuedChartSave } from "./chart-object-state";

type CoalescedUpdate = {
  cancelled: boolean;
  keys: string[];
  onAttempt?: () => void;
  onConflict?: () => void;
  onFailure?: () => void;
  operation: () => Promise<void>;
  revision: number;
  sequence: number;
  session: ChartAssetSession;
  waiters: Array<(saved: boolean) => void>;
};

export function assetIdsFromKeys(keys: string[]) {
  return keys.flatMap((key) => {
    if (key.startsWith("object:")) return [key.slice("object:".length)];
    if (key.startsWith("object-update:")) return [key.slice("object-update:".length)];
    return [];
  });
}

/**
 * 只报最新那条失败；其余的在数量上明说，避免一条消息冒充整个队列。
 */
export function describeFailedSaves(failed: QueuedChartSave[]): ErrorFact | null {
  const last = failed.at(-1);
  if (!last) return null;
  return failed.length > 1
    ? {
        kind: "key",
        zh: "{message}（还有 {count} 处未保存）",
        params: { message: last.message, count: failed.length - 1 },
      }
    : last.message;
}

interface SaveQueueState {
  saveError: ErrorFact | null;
  setSaveError: Dispatch<SetStateAction<ErrorFact | null>>;
  retryingSave: boolean;
  setRetryingSave: Dispatch<SetStateAction<boolean>>;
  assetSaveStates: Record<string, ChartAssetSaveState>;
  setAssetSaveStates: Dispatch<SetStateAction<Record<string, ChartAssetSaveState>>>;
  isActiveSession: (session: ChartAssetSession) => boolean;
  setAssetState: (ids: string[], state: ChartAssetSaveState) => void;
  clearAssetStates: (ids: string[]) => void;
  stashSessionSaves: (previousSymbol: string) => number;
  restoreSessionSaves: (nextSession: ChartAssetSession) => number;
  clearQueueContext: () => number;
  saveQueueRef: MutableRefObject<Promise<void>>;
  failedSavesRef: MutableRefObject<QueuedChartSave[]>;
  stashedFailedSavesRef: MutableRefObject<Map<string, QueuedChartSave[]>>;
  pendingSessionSavesRef: MutableRefObject<Map<string, ChartAssetSession>>;
  coalescedUpdatesRef: MutableRefObject<Map<string, CoalescedUpdate>>;
  deletedAssetSequencesRef: MutableRefObject<Map<string, number>>;
  operationSequenceRef: MutableRefObject<number>;
}

export type { CoalescedUpdate };

export function useSaveQueueState(sessionRef: MutableRefObject<ChartAssetSession>): SaveQueueState {
  const [saveError, setSaveError] = useState<ErrorFact | null>(null);
  // 「重试保存」在飞：那枚按钮点下去必须立刻有动静——重试期间按钮处于 busy，错误提示不闪没。
  const [retryingSave, setRetryingSave] = useState(false);
  const [assetSaveStates, setAssetSaveStates] = useState<Record<string, ChartAssetSaveState>>({});
  const saveQueueRef = useRef(Promise.resolve());
  const failedSavesRef = useRef<QueuedChartSave[]>([]);
  const stashedFailedSavesRef = useRef(new Map<string, QueuedChartSave[]>());
  const pendingSessionSavesRef = useRef(new Map<string, ChartAssetSession>());
  const coalescedUpdatesRef = useRef(new Map<string, CoalescedUpdate>());
  const deletedAssetSequencesRef = useRef(new Map<string, number>());
  const operationSequenceRef = useRef(0);
  const savedTimers = useRef(new Map<string, number>());

  const isActiveSession = useCallback(
    (session: ChartAssetSession) =>
      sessionRef.current.generation === session.generation && sessionRef.current.symbol === session.symbol,
    [sessionRef],
  );

  const setAssetState = useCallback((ids: string[], state: ChartAssetSaveState) => {
    if (!ids.length) return;
    setAssetSaveStates((current) => ({ ...current, ...Object.fromEntries(ids.map((id) => [id, state])) }));
    if (state !== "saved") return;
    ids.forEach((id) => {
      const previous = savedTimers.current.get(id);
      if (previous !== undefined) window.clearTimeout(previous);
      const timer = window.setTimeout(() => {
        setAssetSaveStates((current) => {
          if (current[id] !== "saved") return current;
          const next = { ...current };
          delete next[id];
          return next;
        });
        savedTimers.current.delete(id);
      }, 1_800);
      savedTimers.current.set(id, timer);
    });
  }, []);

  const clearAssetStates = useCallback((ids: string[]) => {
    ids.forEach((id) => {
      const timer = savedTimers.current.get(id);
      if (timer !== undefined) window.clearTimeout(timer);
      savedTimers.current.delete(id);
    });
    setAssetSaveStates((current) => {
      const next = { ...current };
      ids.forEach((id) => delete next[id]);
      return next;
    });
  }, []);

  /** 切换交易对时将当前标的尚未保存成功的改动暂存到标的名下，切回后可继续重试保存。 */
  const stashSessionSaves = useCallback(
    (previousSymbol: string) => {
      const scopedFailed = previousSymbol
        ? failedSavesRef.current.filter(
            (item) => item.session.symbol === previousSymbol && !item.keys.every(isPreferenceKey),
          )
        : [];
      if (previousSymbol && scopedFailed.length > 0) {
        const existing = stashedFailedSavesRef.current.get(previousSymbol) ?? [];
        const byId = new Map(existing.map((item) => [item.id, item]));
        scopedFailed.forEach((item) => byId.set(item.id, item));
        stashedFailedSavesRef.current.set(previousSymbol, [...byId.values()]);
      }
      coalescedUpdatesRef.current.clear();
      deletedAssetSequencesRef.current.clear();
      failedSavesRef.current = failedSavesRef.current.filter((item) => item.keys.every(isPreferenceKey));
      clearAssetStates([...savedTimers.current.keys()]);
      return scopedFailed.length;
    },
    [clearAssetStates],
  );

  /** 切回曾暂存失败改动的交易对时，在服务端快照落定后恢复待重试队列与错误提示。 */
  const restoreSessionSaves = useCallback(
    (nextSession: ChartAssetSession) => {
      if (!nextSession.symbol) return 0;
      const stashed = stashedFailedSavesRef.current.get(nextSession.symbol);
      if (!stashed || stashed.length === 0) return 0;
      stashedFailedSavesRef.current.delete(nextSession.symbol);
      stashed.forEach((item) => {
        item.session.generation = nextSession.generation;
        if (item.op !== "delete") setAssetState(assetIdsFromKeys(item.keys), "error");
      });
      const existingIds = new Set(failedSavesRef.current.map((item) => item.id));
      failedSavesRef.current = [...failedSavesRef.current, ...stashed.filter((item) => !existingIds.has(item.id))];
      setSaveError(describeFailedSaves(failedSavesRef.current));
      return stashed.length;
    },
    [setAssetState],
  );

  /** 换交易对/换会话：队列上下文全部作废。**返回被丢掉、不会再重试的失败与在飞写入数**，让调用方去说。 */
  const clearQueueContext = useCallback(() => {
    const abandonedIds = new Set<string>(failedSavesRef.current.map((item) => item.id));
    for (const id of pendingSessionSavesRef.current.keys()) {
      abandonedIds.add(id);
    }
    pendingSessionSavesRef.current.clear();
    coalescedUpdatesRef.current.clear();
    deletedAssetSequencesRef.current.clear();
    failedSavesRef.current = [];
    clearAssetStates([...savedTimers.current.keys()]);
    return abandonedIds.size;
  }, [clearAssetStates]);

  useEffect(() => {
    const timers = savedTimers.current;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (
        pendingSessionSavesRef.current.size > 0 ||
        failedSavesRef.current.length > 0 ||
        stashedFailedSavesRef.current.size > 0
      ) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, []);

  return {
    saveError,
    setSaveError,
    retryingSave,
    setRetryingSave,
    assetSaveStates,
    setAssetSaveStates,
    isActiveSession,
    setAssetState,
    clearAssetStates,
    stashSessionSaves,
    restoreSessionSaves,
    clearQueueContext,
    saveQueueRef,
    failedSavesRef,
    stashedFailedSavesRef,
    pendingSessionSavesRef,
    coalescedUpdatesRef,
    deletedAssetSequencesRef,
    operationSequenceRef,
  };
}
