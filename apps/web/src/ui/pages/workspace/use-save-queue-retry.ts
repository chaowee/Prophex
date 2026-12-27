import { useCallback, type MutableRefObject } from "react";

import type { ChartAssetSession, QueuedChartSave } from "./chart-object-state";
import { describeFailedSaves, type useSaveQueueState } from "./use-save-queue-state";

export function useSaveQueueRetry({
  sessionRef,
  queue,
  enqueueSave,
}: {
  sessionRef: MutableRefObject<ChartAssetSession>;
  queue: ReturnType<typeof useSaveQueueState>;
  enqueueSave: (
    session: ChartAssetSession,
    operation: () => Promise<void>,
    keys?: string[],
    saveId?: string,
    op?: "create" | "update" | "delete",
    onFailure?: () => void,
    onConflict?: () => void,
    trackFailure?: boolean,
    onAttempt?: () => void,
  ) => Promise<boolean>;
}) {
  const { failedSavesRef, isActiveSession, setRetryingSave, setSaveError } = queue;

  const retrySave = useCallback(
    (keep?: (item: QueuedChartSave) => boolean) => {
      const retries = failedSavesRef.current.filter(
        (retry) => isActiveSession(retry.session) && (!keep || keep(retry)),
      );
      failedSavesRef.current = failedSavesRef.current.filter(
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
        setSaveError(describeFailedSaves(failedSavesRef.current));
      });
    },
    [enqueueSave, failedSavesRef, isActiveSession, setRetryingSave, setSaveError],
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

  return { retrySave, queueChartSave };
}
