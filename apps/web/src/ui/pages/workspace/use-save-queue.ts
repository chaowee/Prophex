import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";

import { zhKey } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import type { ChartAssetSaveState } from "@/ui/patterns/chart-panel/chart-types";
import {
  ChartSaveConflictError,
  decisionOperationLabel,
  isPreferenceKey,
  localChartAssetId,
  refreshFailedLatestOperations,
  type ChartAssetSession,
  type ChartSaveOperation,
  type QueuedChartSave,
} from "./chart-object-state";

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

function assetIdsFromKeys(keys: string[]) {
  return keys.flatMap((key) => {
    if (key.startsWith("object:")) return [key.slice("object:".length)];
    if (key.startsWith("object-update:")) return [key.slice("object-update:".length)];
    return [];
  });
}

function updateAssetId(keys: string[]) {
  return keys.find((key) => key.startsWith("object-update:"))?.slice("object-update:".length) ?? null;
}

function operationLabel(operation: ChartSaveOperation, keys: string[]) {
  // 样式偏好走的是同一条队列、同一个 `op="update"`，但它不是图层：
  // 说成"更新图层未保存"会把人支去画布上找那个并没有变的东西。
  if (keys.length > 0 && keys.every(isPreferenceKey)) return zhKey("工具样式偏好");
  // 建议操作同理：它自己还有行内失败出口，两处说的必须是同一件事。
  const decisionLabel = decisionOperationLabel(keys);
  if (decisionLabel !== null) return decisionLabel;
  if (operation === "create") return zhKey("新建图层");
  if (operation === "delete") return zhKey("删除图层");
  return zhKey("更新图层");
}

/**
 * 界面上那一格只放得下一句话，队列里却可以同时压着好几处没保存成功的写入——
 * 只报最新那条，其余的就凭空消失了（而「重试」会把它们**一起**再发一遍）。
 * 所以那句必须带上还有几处，别让一条消息冒充整个队列。
 */
function describeFailedSaves(failed: QueuedChartSave[]): ErrorFact | null {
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

type RunOutcome = {
  completed: boolean;
  conflict: boolean;
  skipped: boolean;
};

const SKIPPED: RunOutcome = { completed: false, conflict: false, skipped: true };
const COMPLETED: RunOutcome = { completed: true, conflict: false, skipped: false };

/** 这次更新是否已被更晚的删除作废（按该资产最近一次删除的序号判断）。 */
function isSupersededUpdate(
  op: ChartSaveOperation,
  assetIds: string[],
  deletedSequences: ReadonlyMap<string, number>,
  sequence: number,
): boolean {
  return op === "update" && assetIds.some((id) => (deletedSequences.get(id) ?? -1) > sequence);
}

/**
 * 执行一次写入，并处理合并期间被替换（revision 变化）或作废（cancelled/删除）的循环。
 * 判据与顺序与原内联循环一致：作废先于调用，冲突先于抛出，revision 变了就重跑最新那份。
 */
async function runCoalescedOperation(args: {
  coalesced: CoalescedUpdate | null;
  operation: () => Promise<void>;
  currentSequence: () => number;
  isSuperseded: () => boolean;
  onCreateDone: (sequence: number) => void;
}): Promise<RunOutcome> {
  const { coalesced, operation, currentSequence, isSuperseded, onCreateDone } = args;
  do {
    const revision = coalesced?.revision ?? 0;
    const activeSequence = currentSequence();
    if (coalesced?.cancelled || isSuperseded()) return SKIPPED;
    try {
      await (coalesced?.operation ?? operation)();
    } catch (error) {
      if (coalesced && revision !== coalesced.revision) continue;
      if (error instanceof ChartSaveConflictError) {
        coalesced?.onConflict?.();
        return { completed: false, conflict: true, skipped: false };
      }
      throw error;
    }
    if (isSuperseded() || coalesced?.cancelled) return SKIPPED;
    onCreateDone(activeSequence);
    if (coalesced === null || revision === coalesced.revision) return COMPLETED;
  } while (coalesced !== null);
  return SKIPPED;
}

/** Serializes persistence, coalesces updates, and invalidates unsent writes superseded by a deletion. */
export function useSaveQueue(sessionRef: MutableRefObject<ChartAssetSession>) {
  const [saveError, setSaveError] = useState<ErrorFact | null>(null);
  // 「重试保存」在飞：那枚按钮点下去必须立刻有动静——重试期间按钮处于 busy，错误提示不闪没。
  const [retryingSave, setRetryingSave] = useState(false);
  const [assetSaveStates, setAssetSaveStates] = useState<Record<string, ChartAssetSaveState>>({});
  const saveQueue = useRef(Promise.resolve());
  const failedSaves = useRef<QueuedChartSave[]>([]);
  const stashedFailedSaves = useRef(new Map<string, QueuedChartSave[]>());
  const pendingSessionSaves = useRef(new Map<string, ChartAssetSession>());
  const coalescedUpdates = useRef(new Map<string, CoalescedUpdate>());
  const deletedAssetSequences = useRef(new Map<string, number>());
  const operationSequence = useRef(0);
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
        ? failedSaves.current.filter(
            (item) => item.session.symbol === previousSymbol && !item.keys.every(isPreferenceKey),
          )
        : [];
      if (previousSymbol && scopedFailed.length > 0) {
        const existing = stashedFailedSaves.current.get(previousSymbol) ?? [];
        const byId = new Map(existing.map((item) => [item.id, item]));
        scopedFailed.forEach((item) => byId.set(item.id, item));
        stashedFailedSaves.current.set(previousSymbol, [...byId.values()]);
      }
      coalescedUpdates.current.clear();
      deletedAssetSequences.current.clear();
      failedSaves.current = failedSaves.current.filter((item) => item.keys.every(isPreferenceKey));
      clearAssetStates([...savedTimers.current.keys()]);
      return scopedFailed.length;
    },
    [clearAssetStates],
  );

  /** 切回曾暂存失败改动的交易对时，在服务端快照落定后恢复待重试队列与错误提示。 */
  const restoreSessionSaves = useCallback(
    (nextSession: ChartAssetSession) => {
      if (!nextSession.symbol) return 0;
      const stashed = stashedFailedSaves.current.get(nextSession.symbol);
      if (!stashed || stashed.length === 0) return 0;
      stashedFailedSaves.current.delete(nextSession.symbol);
      stashed.forEach((item) => {
        item.session.generation = nextSession.generation;
        if (item.op !== "delete") setAssetState(assetIdsFromKeys(item.keys), "error");
      });
      const existingIds = new Set(failedSaves.current.map((item) => item.id));
      failedSaves.current = [...failedSaves.current, ...stashed.filter((item) => !existingIds.has(item.id))];
      setSaveError(describeFailedSaves(failedSaves.current));
      return stashed.length;
    },
    [setAssetState],
  );

  /** 换交易对/换会话：队列上下文全部作废。**返回被丢掉、不会再重试的失败与在飞写入数**，让调用方去说。 */
  const clearQueueContext = useCallback(() => {
    const abandonedIds = new Set<string>(failedSaves.current.map((item) => item.id));
    for (const id of pendingSessionSaves.current.keys()) {
      abandonedIds.add(id);
    }
    pendingSessionSaves.current.clear();
    coalescedUpdates.current.clear();
    deletedAssetSequences.current.clear();
    failedSaves.current = [];
    clearAssetStates([...savedTimers.current.keys()]);
    return abandonedIds.size;
  }, [clearAssetStates]);

  useEffect(() => {
    const timers = savedTimers.current;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (
        pendingSessionSaves.current.size > 0 ||
        failedSaves.current.length > 0 ||
        stashedFailedSaves.current.size > 0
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

  const enqueueSave = useCallback(
    (
      session: ChartAssetSession,
      operation: () => Promise<void>,
      keys: string[] = [],
      saveId: string = localChartAssetId(),
      op: ChartSaveOperation = "update",
      onFailure?: () => void,
      onConflict?: () => void,
      trackFailure = true,
      onAttempt?: () => void,
    ): Promise<boolean> => {
      const sequence = ++operationSequence.current;
      const assetIds = assetIdsFromKeys(keys);
      const coalesceId = op === "update" ? updateAssetId(keys) : null;
      const trackingId = coalesceId ?? saveId;
      const isSessionScoped = trackFailure && !(keys.length > 0 && keys.every(isPreferenceKey));

      if (op === "delete") {
        assetIds.forEach((id) => {
          deletedAssetSequences.current.set(id, sequence);
          const pending = coalescedUpdates.current.get(id);
          if (pending) {
            pending.cancelled = true;
            coalescedUpdates.current.delete(id);
          }
          pendingSessionSaves.current.delete(id);
        });
      }

      if (coalesceId) {
        const existing = coalescedUpdates.current.get(coalesceId);
        if (existing && isActiveSession(existing.session)) {
          existing.operation = operation;
          existing.keys = keys;
          existing.onAttempt = onAttempt;
          existing.onFailure = onFailure;
          existing.onConflict = onConflict;
          existing.sequence = sequence;
          existing.revision += 1;
          return new Promise<boolean>((resolve) => existing.waiters.push(resolve));
        }
      }

      if (isSessionScoped && isActiveSession(session)) {
        pendingSessionSaves.current.set(trackingId, session);
      }

      let resolveResult: (value: boolean) => void = () => undefined;
      const result = new Promise<boolean>((resolve) => {
        resolveResult = resolve;
      });
      if (isActiveSession(session) && op !== "delete") setAssetState(assetIds, "saving");

      const run = async () => {
        const coalesced: CoalescedUpdate | null = coalesceId
          ? {
              cancelled: false,
              keys,
              onAttempt,
              onConflict,
              onFailure,
              operation,
              revision: 0,
              sequence,
              session,
              waiters: [resolveResult],
            }
          : null;
        if (coalesced && coalesceId) coalescedUpdates.current.set(coalesceId, coalesced);
        const resolveAll = (saved: boolean) =>
          (coalesced?.waiters ?? [resolveResult]).forEach((resolve) => resolve(saved));
        const currentSequence = () => coalesced?.sequence ?? sequence;
        const superseded = () => isSupersededUpdate(op, assetIds, deletedAssetSequences.current, currentSequence());
        const finishCreate = (activeSequence: number) => {
          if (op !== "create") return;
          assetIds.forEach((id) => {
            if ((deletedAssetSequences.current.get(id) ?? Number.POSITIVE_INFINITY) <= activeSequence)
              deletedAssetSequences.current.delete(id);
          });
        };
        try {
          const outcome = superseded()
            ? SKIPPED
            : await runCoalescedOperation({
                coalesced,
                operation,
                currentSequence,
                isSuperseded: superseded,
                onCreateDone: finishCreate,
              });

          const active = isActiveSession(session);
          if (outcome.completed && active) {
            failedSaves.current = refreshFailedLatestOperations(
              failedSaves.current,
              coalesced?.keys ?? keys,
              coalesced?.operation ?? operation,
              coalesced?.onFailure ?? onFailure,
              coalesced?.onAttempt ?? onAttempt,
            );
            failedSaves.current = failedSaves.current.filter((item) => item.id !== saveId);
            if (op === "delete") clearAssetStates(assetIds);
            else setAssetState(assetIds, "saved");
          } else if (outcome.conflict && active) {
            setAssetState(assetIds, "conflict");
          } else if (outcome.skipped && active) {
            clearAssetStates(assetIds);
          }
          resolveAll(outcome.completed && !outcome.conflict);
        } catch (error: unknown) {
          const message: ErrorFact = {
            kind: "key",
            zh: "{operation}未保存：{reason}",
            params: {
              operation: { kind: "key", zh: operationLabel(op, keys) },
              reason: gatewayErrorFact(error, "图层工作区"),
            },
          };
          const failedRecord: QueuedChartSave = {
            id: saveId,
            session,
            operation: coalesced?.operation ?? operation,
            keys: coalesced?.keys ?? keys,
            message,
            op,
            onAttempt: coalesced?.onAttempt ?? onAttempt,
            onFailure: coalesced?.onFailure ?? onFailure,
            onConflict: coalesced?.onConflict ?? onConflict,
          };
          if (isActiveSession(session)) {
            (coalesced?.onFailure ?? onFailure)?.();
            if (trackFailure) {
              failedSaves.current = [...failedSaves.current.filter((item) => item.id !== saveId), failedRecord];
              setAssetState(assetIds, "error");
            }
          } else if (isSessionScoped && session.symbol) {
            const existing = stashedFailedSaves.current.get(session.symbol) ?? [];
            const byId = new Map(existing.map((item) => [item.id, item]));
            byId.set(saveId, failedRecord);
            stashedFailedSaves.current.set(session.symbol, [...byId.values()]);
          }
          resolveAll(false);
        } finally {
          pendingSessionSaves.current.delete(trackingId);
          if (coalesceId && coalescedUpdates.current.get(coalesceId) === coalesced)
            coalescedUpdates.current.delete(coalesceId);
          if (isActiveSession(session)) {
            setSaveError(describeFailedSaves(failedSaves.current));
          }
        }
      };

      saveQueue.current = saveQueue.current.then(run);
      return result;
    },
    [clearAssetStates, isActiveSession, setAssetState],
  );

  const retrySave = useCallback(
    (keep?: (item: QueuedChartSave) => boolean) => {
      const retries = failedSaves.current.filter((retry) => isActiveSession(retry.session) && (!keep || keep(retry)));
      failedSaves.current = failedSaves.current.filter(
        (retry) => !isActiveSession(retry.session) || (keep && !keep(retry)),
      );
      setRetryingSave(true);
      void Promise.all(
        retries.map((retry) => {
          retry.onAttempt?.();
          return enqueueSave(
            retry.session,
            retry.operation,
            retry.keys,
            retry.id,
            retry.op,
            retry.onFailure,
            retry.onConflict,
            true,
            retry.onAttempt,
          );
        }),
      ).finally(() => {
        setRetryingSave(false);
        setSaveError(describeFailedSaves(failedSaves.current));
      });
    },
    [enqueueSave, isActiveSession],
  );

  const queueChartSave = useCallback(
    (operation: () => Promise<void>, keys: string[], options?: { trackFailure?: boolean }) =>
      enqueueSave(
        sessionRef.current,
        operation,
        keys,
        undefined,
        "update",
        undefined,
        undefined,
        options?.trackFailure ?? true,
      ),
    [enqueueSave, sessionRef],
  );

  return {
    saveError,
    setSaveError,
    retryingSave,
    assetSaveStates,
    setAssetSaveStates,
    clearAssetStates,
    clearQueueContext,
    stashSessionSaves,
    restoreSessionSaves,
    enqueueSave,
    retrySave,
    queueChartSave,
    isActiveSession,
  };
}
