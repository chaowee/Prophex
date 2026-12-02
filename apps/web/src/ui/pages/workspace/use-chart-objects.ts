import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartAsset, ChartAssetAnchor, ChartAssetDraft, ChartToolPreference } from "@/ui/patterns/chart-panel";
import { sameAnchors, toChartAssetDraft } from "@/ui/patterns/chart-panel/chart-panel-runtime";
import { loadPriceAlerts, removeAlertsByAssetIdsInStore } from "@/ui/lib/alerts-client";
import type { ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { createChartAsset, deleteChartAsset, loadChartAssets } from "./chart-objects-client";
import { loadChartPreferences, saveChartPreference } from "./chart-workspace-client";
import {
  localChartAssetId,
  preferenceSaveKey,
  type ChartAssetCommand,
  type ChartAssetSession,
} from "./chart-object-state";
import { useChartAssetPersistence } from "./use-chart-object-persistence";
import { useSaveQueue } from "./use-save-queue";

const TRANSIENT_ASSET_NOTICE_MS = 3_500;
const MAX_UNDO_STEPS = 50;

export function useChartAssets(symbol: string) {
  const [objects, setObjectsState] = useState<ChartAsset[]>([]);
  const [preferences, setPreferences] = useState<ChartToolPreference[]>([]);
  const [undoStack, setUndoStack] = useState<ChartAssetCommand[]>([]);
  const [redoStack, setRedoStack] = useState<ChartAssetCommand[]>([]);
  const [chartAssetNotice, setChartAssetNotice] = useState<{
    message: ErrorFact;
    tone: "error" | "info";
  } | null>(null);
  const sessionRef = useRef<ChartAssetSession>({ generation: 0, symbol });
  const previousSymbolRef = useRef(symbol);
  const objectsRef = useRef<ChartAsset[]>([]);
  const setObjects = useCallback<Dispatch<SetStateAction<ChartAsset[]>>>((updater) => {
    setObjectsState((current) => {
      const next = typeof updater === "function" ? updater(current) : updater;
      objectsRef.current = next;
      return next;
    });
  }, []);
  const serverVersionsRef = useRef(new Map<string, number>());
  const committedAssetsRef = useRef(new Map<string, ChartAsset>());
  const preferenceVersionsRef = useRef(new Map<ChartAssetKind, number>());
  const undoStackRef = useRef<ChartAssetCommand[]>([]);
  const redoStackRef = useRef<ChartAssetCommand[]>([]);
  const setCommandStacks = useCallback((undo: ChartAssetCommand[], redo: ChartAssetCommand[]) => {
    undoStackRef.current = undo;
    redoStackRef.current = redo;
    setUndoStack(undo);
    setRedoStack(redo);
  }, []);
  const {
    saveError,
    setSaveError,
    retryingSave,
    assetSaveStates,
    setAssetSaveStates,
    clearAssetStates,
    stashSessionSaves,
    restoreSessionSaves,
    enqueueSave,
    retrySave,
    queueChartSave,
    isActiveSession,
  } = useSaveQueue(sessionRef);
  const {
    rememberLoadedVersions,
    applySavedAssetIfCurrent,
    restoreOrCreate,
    refreshObjects,
    persistAssetUpdate,
    handleSaveConflict,
  } = useChartAssetPersistence({
    sessionRef,
    serverVersionsRef,
    committedAssetsRef,
    undoStackRef,
    redoStackRef,
    setObjects,
    setCommandStacks,
    setChartAssetNotice,
    isActiveSession,
  });

  useEffect(() => {
    if (!chartAssetNotice || chartAssetNotice.tone !== "info") return;
    const timer = window.setTimeout(() => {
      setChartAssetNotice((current) => (current === chartAssetNotice ? null : current));
    }, TRANSIENT_ASSET_NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [chartAssetNotice]);
  useEffect(() => {
    const previousSymbol = previousSymbolRef.current;
    previousSymbolRef.current = symbol;
    const session = { generation: sessionRef.current.generation + 1, symbol };
    let disposed = false;
    sessionRef.current = session;
    preferenceVersionsRef.current.clear();
    serverVersionsRef.current.clear();
    committedAssetsRef.current.clear();
    const stashedCount = stashSessionSaves(previousSymbol);
    setObjects([]);
    setCommandStacks([], []);
    setSaveError(null);
    setAssetSaveStates({});
    setChartAssetNotice(null);
    if (stashedCount > 0) {
      setChartAssetNotice({
        message: {
          kind: "key",
          zh: "上一个交易对还有 {count} 处改动没保存成功，已暂存待重试；切回该交易对后可继续重试保存。",
          params: { count: stashedCount },
        },
        tone: "error",
      });
    }
    if (!symbol) return;
    void Promise.all([loadChartAssets(symbol), loadChartPreferences()])
      .then(([nextAssets, nextPreferences]) => {
        if (disposed || !isActiveSession(session)) return;
        rememberLoadedVersions(nextAssets);
        setObjects(nextAssets);
        setPreferences(nextPreferences);
        restoreSessionSaves(session);
      })
      .catch(() => {
        if (disposed || !isActiveSession(session)) return;
        setChartAssetNotice({
          message: {
            kind: "key",
            zh: "图层工作区这次没读到——图上现在没有你的图层，但库里的并没有丢；切换交易对或刷新页面会再问一次。",
          },
          tone: "error",
        });
      });
    return () => {
      disposed = true;
    };
  }, [
    isActiveSession,
    rememberLoadedVersions,
    restoreSessionSaves,
    setCommandStacks,
    setObjects,
    setSaveError,
    setAssetSaveStates,
    stashSessionSaves,
    symbol,
  ]);
  useEffect(() => {
    objectsRef.current = objects;
  }, [objects]);
  const record = useCallback(
    (command: ChartAssetCommand) => {
      const nextUndo = [...undoStackRef.current, command].slice(-MAX_UNDO_STEPS);
      setCommandStacks(nextUndo, []);
    },
    [setCommandStacks],
  );
  const create = useCallback(
    (draft: ChartAssetDraft) => {
      if (!symbol) return;
      const session = sessionRef.current;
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
            session,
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
            session,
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
        session,
        async () => {
          const saved = await createChartAsset(symbol, {
            ...toChartAssetDraft(object),
            asset_id: object.asset_id,
          });
          // 若 POST 飞行期间用户已拖拽或修改过该图层，仅合并服务端版本号与时间戳，绝不回跳旧锚点。
          applySavedAssetIfCurrent(session, object, saved, object);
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
    [applySavedAssetIfCurrent, enqueueSave, record, restoreOrCreate, setCommandStacks, setObjects, symbol],
  );
  const updateMany = useCallback(
    (nextAssets: ChartAsset[]) => {
      const byId = new Map(nextAssets.map((item) => [item.asset_id, item]));
      const previous = objectsRef.current.filter((item) => byId.has(item.asset_id));
      if (!previous.length) return;
      const session = sessionRef.current;
      const apply = (values: ChartAsset[]) => {
        const replacements = new Map(values.map((item) => [item.asset_id, item]));
        setObjects((current) => current.map((item) => replacements.get(item.asset_id) ?? item));
        values.forEach((value) => {
          const fallbackBaseline = previous.find((item) => item.asset_id === value.asset_id);
          const applyOne = () =>
            setObjects((current) => current.map((item) => (item.asset_id === value.asset_id ? value : item)));
          enqueueSave(
            session,
            async () =>
              persistAssetUpdate(session, value, committedAssetsRef.current.get(value.asset_id) ?? fallbackBaseline),
            [`object-update:${value.asset_id}`],
            undefined,
            "update",
            () => {
              const baseline = committedAssetsRef.current.get(value.asset_id) ?? fallbackBaseline;
              if (!baseline) return;
              setObjects((current) => current.map((item) => (item === value ? baseline : item)));
            },
            () => handleSaveConflict(value.asset_id),
            true,
            applyOne,
          );
        });
      };
      apply(nextAssets);
      record({
        assetIds: nextAssets.map((item) => item.asset_id),
        undo: () => apply(previous),
        redo: () => apply(nextAssets),
      });
    },
    [enqueueSave, handleSaveConflict, persistAssetUpdate, record, setObjects],
  );
  const update = useCallback((nextAsset: ChartAsset) => updateMany([nextAsset]), [updateMany]);
  const commitMove = useCallback(
    (assetId: string, anchors: ChartAssetAnchor[]) => {
      const current = objectsRef.current.find((item) => item.asset_id === assetId);
      if (!current || sameAnchors(anchors, current.anchors)) return;
      const nextAsset: ChartAsset = { ...current, anchors };
      const previous = current;
      const session = sessionRef.current;
      const apply = (value: ChartAsset) => {
        const applyOne = () =>
          setObjects((items) => items.map((item) => (item.asset_id === value.asset_id ? value : item)));
        applyOne();
        enqueueSave(
          session,
          async () => persistAssetUpdate(session, value, committedAssetsRef.current.get(value.asset_id) ?? previous),
          [`object-update:${value.asset_id}`],
          undefined,
          "update",
          () => {
            const baseline = committedAssetsRef.current.get(value.asset_id) ?? previous;
            setObjects((items) => items.map((item) => (item === value ? baseline : item)));
          },
          () => handleSaveConflict(value.asset_id),
          true,
          applyOne,
        );
      };
      apply(nextAsset);
      record({
        assetIds: [assetId],
        undo: () => apply(previous),
        redo: () => apply(nextAsset),
      });
    },
    [enqueueSave, handleSaveConflict, persistAssetUpdate, record, setObjects],
  );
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
      const session = sessionRef.current;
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
            session,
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
            session,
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
    [clearAssetStates, enqueueSave, record, restoreOrCreate, setObjects],
  );
  const remove = useCallback((assetId: string) => removeMany([assetId]), [removeMany]);
  const savePreference = useCallback(
    (tool: ChartAssetKind, style: Record<string, unknown>) => {
      const session = sessionRef.current;
      const version = (preferenceVersionsRef.current.get(tool) ?? 0) + 1;
      preferenceVersionsRef.current.set(tool, version);
      setPreferences((current) => [
        { tool, style, updated_at: new Date().toISOString() },
        ...current.filter((item) => item.tool !== tool),
      ]);
      enqueueSave(session, async () => {
        const saved = await saveChartPreference(tool, style);
        if (isActiveSession(session) && preferenceVersionsRef.current.get(tool) === version)
          setPreferences((current) => [saved, ...current.filter((item) => item.tool !== tool)]);
      }, [preferenceSaveKey(tool)]);
    },
    [enqueueSave, isActiveSession],
  );
  const undo = useCallback(() => {
    const command = undoStackRef.current.at(-1);
    if (!command) return;
    setCommandStacks(undoStackRef.current.slice(0, -1), [...redoStackRef.current, command]);
    command.undo();
  }, [setCommandStacks]);
  const redo = useCallback(() => {
    const command = redoStackRef.current.at(-1);
    if (!command) return;
    setCommandStacks([...undoStackRef.current, command], redoStackRef.current.slice(0, -1));
    command.redo();
  }, [setCommandStacks]);
  const retryChartAssetSave = useCallback(() => {
    retrySave();
  }, [retrySave]);
  return {
    chartAssets: objects,
    chartAssetNotice,
    chartPreferences: preferences,
    createChartAsset: create,
    deleteChartAsset: remove,
    deleteChartAssets: removeMany,
    updateChartAsset: update,
    updateChartAssets: updateMany,
    commitChartAssetMove: commitMove,
    saveChartPreference: savePreference,
    undoChartCommand: undo,
    redoChartCommand: redo,
    canUndoChartCommand: undoStack.length > 0,
    canRedoChartCommand: redoStack.length > 0,
    chartAssetSaveError: saveError,
    chartAssetSaveStates: assetSaveStates,
    retryChartAssetSave,
    // 「重试保存」在飞：那枚按钮据此进入"重试中…"并按住（否则点一下那句话就消失，
    // 失败的话几秒后原样回来——读起来与"没点过"一样）。
    retryingChartAssetSave: retryingSave,
    refreshChartAssets: refreshObjects,
    queueChartSave,
  };
}
