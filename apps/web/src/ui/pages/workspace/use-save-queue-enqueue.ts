import { useCallback } from "react";

import { zhKey } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import type { ChartAssetSession, ChartSaveOperation, QueuedChartSave } from "./chart-object-state";
import {
  ChartSaveConflictError,
  isPreferenceKey,
  localChartAssetId,
  refreshFailedLatestOperations,
} from "./chart-object-state";
import {
  assetIdsFromKeys,
  describeFailedSaves,
  type CoalescedUpdate,
  type useSaveQueueState,
} from "./use-save-queue-state";

function updateAssetId(keys: string[]) {
  return keys.find((key) => key.startsWith("object-update:"))?.slice("object-update:".length) ?? null;
}

function operationLabel(operation: ChartSaveOperation, keys: string[]) {
  // 样式偏好走的是同一条队列、同一个 `op="update"`，但它不是图层：
  // 说成"更新图层未保存"会把人支去画布上找那个并没有变的东西。
  if (keys.length > 0 && keys.every(isPreferenceKey)) return zhKey("工具样式偏好");
  if (operation === "create") return zhKey("新建图层");
  if (operation === "delete") return zhKey("删除图层");
  return zhKey("更新图层");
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

export function useSaveQueueEnqueue({ queue }: { queue: ReturnType<typeof useSaveQueueState> }) {
  const {
    saveQueueRef,
    failedSavesRef,
    stashedFailedSavesRef,
    pendingSessionSavesRef,
    coalescedUpdatesRef,
    deletedAssetSequencesRef,
    operationSequenceRef,
    isActiveSession,
    setAssetState,
    clearAssetStates,
    setSaveError,
  } = queue;

  return useCallback(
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
      const sequence = ++operationSequenceRef.current;
      const assetIds = assetIdsFromKeys(keys);
      const coalesceId = op === "update" ? updateAssetId(keys) : null;
      const trackingId = coalesceId ?? saveId;
      const isSessionScoped = trackFailure && !(keys.length > 0 && keys.every(isPreferenceKey));

      if (op === "delete") {
        assetIds.forEach((id) => {
          deletedAssetSequencesRef.current.set(id, sequence);
          const pending = coalescedUpdatesRef.current.get(id);
          if (pending) {
            pending.cancelled = true;
            coalescedUpdatesRef.current.delete(id);
          }
          pendingSessionSavesRef.current.delete(id);
        });
      }

      if (coalesceId) {
        const existing = coalescedUpdatesRef.current.get(coalesceId);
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
        pendingSessionSavesRef.current.set(trackingId, session);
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
        if (coalesced && coalesceId) coalescedUpdatesRef.current.set(coalesceId, coalesced);
        const resolveAll = (saved: boolean) =>
          (coalesced?.waiters ?? [resolveResult]).forEach((resolve) => resolve(saved));
        const currentSequence = () => coalesced?.sequence ?? sequence;
        const superseded = () => isSupersededUpdate(op, assetIds, deletedAssetSequencesRef.current, currentSequence());
        const finishCreate = (activeSequence: number) => {
          if (op !== "create") return;
          assetIds.forEach((id) => {
            if ((deletedAssetSequencesRef.current.get(id) ?? Number.POSITIVE_INFINITY) <= activeSequence)
              deletedAssetSequencesRef.current.delete(id);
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
            failedSavesRef.current = refreshFailedLatestOperations(
              failedSavesRef.current,
              coalesced?.keys ?? keys,
              coalesced?.operation ?? operation,
              coalesced?.onFailure ?? onFailure,
              coalesced?.onAttempt ?? onAttempt,
            );
            failedSavesRef.current = failedSavesRef.current.filter((item) => item.id !== saveId);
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
              failedSavesRef.current = [...failedSavesRef.current.filter((item) => item.id !== saveId), failedRecord];
              setAssetState(assetIds, "error");
            }
          } else if (isSessionScoped && session.symbol) {
            const existing = stashedFailedSavesRef.current.get(session.symbol) ?? [];
            const byId = new Map(existing.map((item) => [item.id, item]));
            byId.set(saveId, failedRecord);
            stashedFailedSavesRef.current.set(session.symbol, [...byId.values()]);
          }
          resolveAll(false);
        } finally {
          pendingSessionSavesRef.current.delete(trackingId);
          if (coalesceId && coalescedUpdatesRef.current.get(coalesceId) === coalesced)
            coalescedUpdatesRef.current.delete(coalesceId);
          if (isActiveSession(session)) {
            setSaveError(describeFailedSaves(failedSavesRef.current));
          }
        }
      };

      saveQueueRef.current = saveQueueRef.current.then(run);
      return result;
    },
    [
      clearAssetStates,
      coalescedUpdatesRef,
      deletedAssetSequencesRef,
      failedSavesRef,
      isActiveSession,
      operationSequenceRef,
      pendingSessionSavesRef,
      saveQueueRef,
      setAssetState,
      setSaveError,
      stashedFailedSavesRef,
    ],
  );
}
