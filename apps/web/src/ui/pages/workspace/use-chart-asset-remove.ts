import { useCallback } from "react";

import { loadPriceAlerts, removeAlertsByAssetIdsInStore } from "@/ui/lib/alerts-client";
import { logger } from "@/ui/lib/logger";
import { deleteChartAsset } from "@/ui/domains/workspace/chart-objects-client";
import type { ChartAssetSessionState } from "./use-chart-asset-session";

export function useChartAssetRemove({ session }: { session: ChartAssetSessionState }) {
  const {
    objectsRef,
    sessionRef,
    setObjects,
    setChartAssetNotice,
    clearAssetStates,
    enqueueSave,
    restoreOrCreate,
    record,
  } = session;

  const removeMany = useCallback(
    (assetIds: string[]) => {
      const idSet = new Set(assetIds);
      const requested = objectsRef.current.filter((item) => idSet.has(item.asset_id));
      const previous = requested.filter((item) => item.style.locked !== true);
      const skippedLocked = requested.length - previous.length;
      if (!previous.length) {
        if (skippedLocked > 0)
          setChartAssetNotice({
            message: { kind: "key", zh: "已锁定 {count} 个图层，未删除。", params: { count: skippedLocked } },
            tone: "info",
          });
        return;
      }
      if (skippedLocked > 0) {
        setChartAssetNotice({
          message: {
            kind: "key",
            zh: "已删除 {deleted} 个图层；{skipped} 个已锁定图层未删除。",
            params: { deleted: previous.length, skipped: skippedLocked },
          },
          tone: "info",
        });
      }
      const deleteSet = new Set(previous.map((item) => item.asset_id));
      const currentSession = sessionRef.current;
      const applyDelete = () => {
        setObjects((current) => current.filter((item) => !deleteSet.has(item.asset_id)));
        clearAssetStates([...deleteSet]);
        removeAlertsByAssetIdsInStore(deleteSet);
        previous.forEach((object) => {
          const removeOne = () => {
            setObjects((current) => current.filter((item) => item.asset_id !== object.asset_id));
            clearAssetStates([object.asset_id]);
            removeAlertsByAssetIdsInStore([object.asset_id]);
          };
          enqueueSave(
            currentSession,
            () => deleteChartAsset(object.asset_id),
            [`object:${object.asset_id}`],
            undefined,
            "delete",
            () => {
              setObjects((current) =>
                current.some((item) => item.asset_id === object.asset_id) ? current : [...current, object],
              );
              void loadPriceAlerts().catch((error: unknown) => {
                logger.debug("refresh alerts after delete rollback skipped", { error: String(error) });
              });
            },
            undefined,
            true,
            removeOne,
          );
        });
      };
      const applyRestore = () => {
        setObjects((current) => [...current.filter((item) => !deleteSet.has(item.asset_id)), ...previous]);
        previous.forEach((asset) => {
          const restoreOne = () =>
            setObjects((current) =>
              current.some((item) => item.asset_id === asset.asset_id) ? current : [...current, asset],
            );
          enqueueSave(
            currentSession,
            () => restoreOrCreate(asset),
            [`object:${asset.asset_id}`],
            undefined,
            "create",
            () => {
              setObjects((current) => current.filter((item) => item.asset_id !== asset.asset_id));
            },
            undefined,
            true,
            restoreOne,
          );
        });
      };
      applyDelete();
      record({
        assetIds: previous.map((item) => item.asset_id),
        undo: applyRestore,
        redo: applyDelete,
      });
    },
    [clearAssetStates, enqueueSave, objectsRef, record, restoreOrCreate, sessionRef, setChartAssetNotice, setObjects],
  );

  const remove = useCallback((assetId: string) => removeMany([assetId]), [removeMany]);

  return { removeMany, remove };
}
