import { useCallback, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import type { ChartAsset } from "@/ui/domains/workspace/chart-panel";
import { toChartAssetDraft } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { loadPriceAlerts } from "@/ui/lib/alerts-client";
import { GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import {
  createChartAsset,
  loadChartAssets,
  restoreChartAsset,
  updateChartAsset,
} from "@/ui/domains/workspace/chart-objects-client";
import { ChartSaveConflictError, type ChartAssetCommand, type ChartAssetSession } from "./chart-object-state";

interface UseChartAssetPersistenceOptions {
  sessionRef: MutableRefObject<ChartAssetSession>;
  serverVersionsRef: MutableRefObject<Map<string, number>>;
  committedAssetsRef: MutableRefObject<Map<string, ChartAsset>>;
  undoStackRef: MutableRefObject<ChartAssetCommand[]>;
  redoStackRef: MutableRefObject<ChartAssetCommand[]>;
  setObjects: Dispatch<SetStateAction<ChartAsset[]>>;
  setCommandStacks: (undo: ChartAssetCommand[], redo: ChartAssetCommand[]) => void;
  setChartAssetNotice: Dispatch<SetStateAction<{ message: ErrorFact; tone: "error" | "info" } | null>>;
  isActiveSession: (session: ChartAssetSession) => boolean;
}

export function useChartAssetPersistence({
  sessionRef,
  serverVersionsRef,
  committedAssetsRef,
  undoStackRef,
  redoStackRef,
  setObjects,
  setCommandStacks,
  setChartAssetNotice,
  isActiveSession,
}: UseChartAssetPersistenceOptions) {
  const rememberServerVersion = useCallback(
    (asset: ChartAsset) => {
      committedAssetsRef.current.set(asset.asset_id, asset);
      if (typeof asset.version === "number") {
        serverVersionsRef.current.set(asset.asset_id, asset.version);
      }
    },
    [committedAssetsRef, serverVersionsRef],
  );

  const rememberLoadedVersions = useCallback(
    (assets: ChartAsset[]) => {
      for (const asset of assets) {
        committedAssetsRef.current.set(asset.asset_id, asset);
        if (typeof asset.version !== "number") continue;
        const known = serverVersionsRef.current.get(asset.asset_id);
        if (known === undefined || asset.version > known) {
          serverVersionsRef.current.set(asset.asset_id, asset.version);
        }
      }
    },
    [committedAssetsRef, serverVersionsRef],
  );

  const applySavedAssetIfCurrent = useCallback(
    (session: ChartAssetSession, submitted: ChartAsset, saved: ChartAsset | undefined, baseline?: ChartAsset) => {
      if (!saved) return;
      rememberServerVersion(saved);
      if (!isActiveSession(session)) return;
      setObjects((current) =>
        current.map((item) => {
          if (item.asset_id !== submitted.asset_id) return item;
          if (item === submitted || (baseline && item === baseline)) return saved;
          return {
            ...item,
            version: saved.version,
            created_at: saved.created_at,
            updated_at: saved.updated_at,
          };
        }),
      );
    },
    [isActiveSession, rememberServerVersion, setObjects],
  );

  const restoreOrCreate = useCallback(
    async (asset: ChartAsset) => {
      try {
        const restored = await restoreChartAsset(asset.asset_id);
        const { restored_paused_alerts: pausedAlerts = 0, ...cleanRestored } = restored;
        rememberServerVersion(cleanRestored);
        if (pausedAlerts > 0) {
          void loadPriceAlerts().catch((error: unknown) => {
            logger.debug("refresh alerts after asset restore skipped", { error: String(error) });
          });
          setChartAssetNotice({
            message: {
              kind: "key",
              zh: "已恢复图层，关联的 {count} 条触价提醒已按暂停状态恢复，可随时重新启用。",
              params: { count: pausedAlerts },
            },
            tone: "info",
          });
        }
      } catch (error) {
        if (error instanceof GatewayRequestError && error.status === 404) {
          const created = await createChartAsset(asset.symbol, {
            ...toChartAssetDraft(asset),
            asset_id: asset.asset_id,
          });
          rememberServerVersion(created);
          return;
        }
        throw error;
      }
    },
    [rememberServerVersion, setChartAssetNotice],
  );

  const refreshObjects = useCallback(async () => {
    const session = sessionRef.current;
    if (!session.symbol) return;
    const next = await loadChartAssets(session.symbol);
    if (isActiveSession(session)) {
      rememberLoadedVersions(next);
      setObjects(next);
    }
  }, [isActiveSession, rememberLoadedVersions, sessionRef, setObjects]);

  const persistUpdate = useCallback(async (value: ChartAsset) => {
    try {
      return await updateChartAsset(value);
    } catch (error) {
      if (error instanceof GatewayRequestError && error.status === 409) {
        throw new ChartSaveConflictError();
      }
      throw error;
    }
  }, []);

  const persistAssetUpdate = useCallback(
    async (session: ChartAssetSession, value: ChartAsset, baseline?: ChartAsset) => {
      const version = serverVersionsRef.current.get(value.asset_id) ?? value.version;
      const payload = version === value.version ? value : { ...value, version };
      const saved = await persistUpdate(payload);
      applySavedAssetIfCurrent(session, value, saved, baseline);
      if (value.kind === "horizontal_line" || value.kind === "rectangle" || value.kind === "anchored_vwap") {
        void loadPriceAlerts().catch((error: unknown) => {
          logger.debug("refresh alerts after asset update skipped", { error: String(error) });
        });
      }
    },
    [applySavedAssetIfCurrent, persistUpdate, serverVersionsRef],
  );

  const handleSaveConflict = useCallback(
    (conflictedAssetId?: string) => {
      if (conflictedAssetId) {
        const keep = (command: ChartAssetCommand) => !command.assetIds?.includes(conflictedAssetId);
        setCommandStacks(undoStackRef.current.filter(keep), redoStackRef.current.filter(keep));
      }
      void refreshObjects()
        .then(() => {
          setChartAssetNotice({
            message: {
              kind: "key",
              zh: "图层已被其他窗口修改，已按服务器版本刷新，请重新编辑后保存。",
            },
            tone: "error",
          });
        })
        .catch(() => {
          setChartAssetNotice({
            message: {
              kind: "key",
              zh: "图层已被其他窗口修改，服务器版本这次没读到，请重新编辑后保存。",
            },
            tone: "error",
          });
        });
    },
    [redoStackRef, refreshObjects, setChartAssetNotice, setCommandStacks, undoStackRef],
  );

  return {
    rememberServerVersion,
    rememberLoadedVersions,
    applySavedAssetIfCurrent,
    restoreOrCreate,
    refreshObjects,
    persistAssetUpdate,
    handleSaveConflict,
  };
}
