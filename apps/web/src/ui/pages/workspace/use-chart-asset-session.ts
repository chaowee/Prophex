import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartAsset, ChartToolPreference } from "@/ui/domains/workspace/chart-panel";
import type { ErrorFact } from "@/ui/lib/gateway-client";
import { loadChartAssets } from "@/ui/domains/workspace/chart-objects-client";
import { loadChartPreferences } from "@/ui/domains/workspace/chart-workspace-client";
import type { ChartAssetCommand, ChartAssetSession } from "./chart-object-state";
import { useChartAssetPersistence } from "./use-chart-object-persistence";
import { useSaveQueue } from "./use-save-queue";

const TRANSIENT_ASSET_NOTICE_MS = 3_500;
const MAX_UNDO_STEPS = 50;

export function useChartAssetSession(symbol: string) {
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

  return {
    objects,
    setObjects,
    objectsRef,
    preferences,
    setPreferences,
    undoStack,
    redoStack,
    chartAssetNotice,
    setChartAssetNotice,
    sessionRef,
    serverVersionsRef,
    committedAssetsRef,
    preferenceVersionsRef,
    undoStackRef,
    redoStackRef,
    setCommandStacks,
    saveError,
    setSaveError,
    retryingSave,
    assetSaveStates,
    clearAssetStates,
    enqueueSave,
    retrySave,
    queueChartSave,
    isActiveSession,
    rememberLoadedVersions,
    applySavedAssetIfCurrent,
    restoreOrCreate,
    refreshObjects,
    persistAssetUpdate,
    handleSaveConflict,
    record,
  };
}

export type ChartAssetSessionState = ReturnType<typeof useChartAssetSession>;
