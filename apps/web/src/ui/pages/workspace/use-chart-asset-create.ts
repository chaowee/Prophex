import { useCallback } from "react";

import type { ChartAsset, ChartAssetDraft } from "@/ui/domains/workspace/chart-panel";
import { toChartAssetDraft } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { removeAlertsByAssetIdsInStore } from "@/ui/lib/alerts-client";
import { createChartAsset, deleteChartAsset } from "@/ui/domains/workspace/chart-objects-client";
import { localChartAssetId, type ChartAssetCommand } from "./chart-object-state";
import type { ChartAssetSessionState } from "./use-chart-asset-session";

export function useChartAssetCreate({ session, symbol }: { session: ChartAssetSessionState; symbol: string }) {
  const {
    sessionRef,
    undoStackRef,
    redoStackRef,
    setCommandStacks,
    setObjects,
    enqueueSave,
    applySavedAssetIfCurrent,
    restoreOrCreate,
    record,
  } = session;

  const create = useCallback(
    (draft: ChartAssetDraft) => {
      if (!symbol) return;
      const currentSession = sessionRef.current;
      const now = new Date().toISOString();
      const object: ChartAsset = {
        ...draft,
        visibility_start_at: draft.visibility_start_at ?? null,
        visibility_end_at: draft.visibility_end_at ?? null,
        asset_id: localChartAssetId(),
        symbol,
        created_at: now,
        updated_at: now,
      };
      const apply = () =>
        setObjects((current) =>
          current.some((item) => item.asset_id === object.asset_id) ? current : [...current, object],
        );
      const remove = () => setObjects((current) => current.filter((item) => item.asset_id !== object.asset_id));
      const command: ChartAssetCommand = {
        assetIds: [object.asset_id],
        undo: () => {
          remove();
          removeAlertsByAssetIdsInStore([object.asset_id]);
          enqueueSave(
            currentSession,
            () => deleteChartAsset(object.asset_id),
            [`object:${object.asset_id}`],
            undefined,
            "delete",
            apply,
            undefined,
            true,
            remove,
          );
        },
        redo: () => {
          apply();
          enqueueSave(
            currentSession,
            () => restoreOrCreate(object),
            [`object:${object.asset_id}`],
            undefined,
            "create",
            () => {
              setObjects((current) => current.filter((item) => item.asset_id !== object.asset_id));
            },
            undefined,
            true,
            apply,
          );
        },
      };
      const restoreCreatedOnRetry = () => {
        apply();
        if (!undoStackRef.current.includes(command) && !redoStackRef.current.includes(command)) {
          setCommandStacks([...undoStackRef.current, command], redoStackRef.current);
        }
      };
      apply();
      enqueueSave(
        currentSession,
        async () => {
          const saved = await createChartAsset(symbol, {
            ...toChartAssetDraft(object),
            asset_id: object.asset_id,
          });
          // 若 POST 飞行期间用户已拖拽或修改过该图层，仅合并服务端版本号与时间戳，绝不回跳旧锚点。
          applySavedAssetIfCurrent(currentSession, object, saved, object);
        },
        [`object:${object.asset_id}`],
        undefined,
        "create",
        () => {
          setObjects((current) => current.filter((item) => item.asset_id !== object.asset_id));
          setCommandStacks(
            undoStackRef.current.filter((entry) => entry !== command),
            redoStackRef.current.filter((entry) => entry !== command),
          );
        },
        undefined,
        true,
        restoreCreatedOnRetry,
      );
      record(command);
    },
    [
      applySavedAssetIfCurrent,
      enqueueSave,
      redoStackRef,
      record,
      restoreOrCreate,
      sessionRef,
      setCommandStacks,
      setObjects,
      symbol,
      undoStackRef,
    ],
  );

  const undo = useCallback(() => {
    const command = undoStackRef.current.at(-1);
    if (!command) return;
    setCommandStacks(undoStackRef.current.slice(0, -1), [...redoStackRef.current, command]);
    command.undo();
  }, [redoStackRef, setCommandStacks, undoStackRef]);

  const redo = useCallback(() => {
    const command = redoStackRef.current.at(-1);
    if (!command) return;
    setCommandStacks([...undoStackRef.current, command], redoStackRef.current.slice(0, -1));
    command.redo();
  }, [redoStackRef, setCommandStacks, undoStackRef]);

  return { create, undo, redo };
}
