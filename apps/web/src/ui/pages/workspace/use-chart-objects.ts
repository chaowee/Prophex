import { useCallback } from "react";

import { useChartAssetCreate } from "./use-chart-asset-create";
import { useChartAssetRemove } from "./use-chart-asset-remove";
import { useChartAssetSession } from "./use-chart-asset-session";
import { useChartAssetUpdate } from "./use-chart-asset-update";

export function useChartAssets(symbol: string) {
  const session = useChartAssetSession(symbol);
  const createCommands = useChartAssetCreate({ session, symbol });
  const updateCommands = useChartAssetUpdate({ session });
  const removeCommands = useChartAssetRemove({ session });
  const retrySave = session.retrySave;
  const retryChartAssetSave = useCallback(() => {
    retrySave();
  }, [retrySave]);

  return {
    chartAssets: session.objects,
    chartAssetNotice: session.chartAssetNotice,
    chartPreferences: session.preferences,
    createChartAsset: createCommands.create,
    deleteChartAsset: removeCommands.remove,
    deleteChartAssets: removeCommands.removeMany,
    updateChartAsset: updateCommands.update,
    updateChartAssets: updateCommands.updateMany,
    commitChartAssetMove: updateCommands.commitMove,
    saveChartPreference: updateCommands.savePreference,
    undoChartCommand: createCommands.undo,
    redoChartCommand: createCommands.redo,
    canUndoChartCommand: session.undoStack.length > 0,
    canRedoChartCommand: session.redoStack.length > 0,
    chartAssetSaveError: session.saveError,
    chartAssetSaveStates: session.assetSaveStates,
    retryChartAssetSave,
    // 「重试保存」在飞：那枚按钮据此进入"重试中…"并按住（否则点一下那句话就消失，
    // 失败的话几秒后原样回来——读起来与"没点过"一样）。
    retryingChartAssetSave: session.retryingSave,
    refreshChartAssets: session.refreshObjects,
    queueChartSave: session.queueChartSave,
  };
}
