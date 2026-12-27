import type { MutableRefObject } from "react";

import type { ChartAssetSession } from "./chart-object-state";
import { useSaveQueueEnqueue } from "./use-save-queue-enqueue";
import { useSaveQueueRetry } from "./use-save-queue-retry";
import { useSaveQueueState } from "./use-save-queue-state";

/** Serializes persistence, coalesces updates, and invalidates unsent writes superseded by a deletion. */
export function useSaveQueue(sessionRef: MutableRefObject<ChartAssetSession>) {
  const queue = useSaveQueueState(sessionRef);
  const enqueueSave = useSaveQueueEnqueue({ queue });
  const { retrySave, queueChartSave } = useSaveQueueRetry({ sessionRef, queue, enqueueSave });

  return {
    saveError: queue.saveError,
    setSaveError: queue.setSaveError,
    retryingSave: queue.retryingSave,
    assetSaveStates: queue.assetSaveStates,
    setAssetSaveStates: queue.setAssetSaveStates,
    clearAssetStates: queue.clearAssetStates,
    clearQueueContext: queue.clearQueueContext,
    stashSessionSaves: queue.stashSessionSaves,
    restoreSessionSaves: queue.restoreSessionSaves,
    enqueueSave,
    retrySave,
    queueChartSave,
    isActiveSession: queue.isActiveSession,
  };
}
