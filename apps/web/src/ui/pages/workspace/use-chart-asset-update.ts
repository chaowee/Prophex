import { useCallback } from "react";

import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartAsset, ChartAssetAnchor } from "@/ui/domains/workspace/chart-panel";
import { sameAnchors } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { saveChartPreference } from "@/ui/domains/workspace/chart-workspace-client";
import { preferenceSaveKey } from "./chart-object-state";
import type { ChartAssetSessionState } from "./use-chart-asset-session";

export function useChartAssetUpdate({ session }: { session: ChartAssetSessionState }) {
  const {
    objectsRef,
    sessionRef,
    committedAssetsRef,
    preferenceVersionsRef,
    setObjects,
    setPreferences,
    enqueueSave,
    persistAssetUpdate,
    handleSaveConflict,
    record,
    isActiveSession,
  } = session;

  const updateMany = useCallback(
    (nextAssets: ChartAsset[]) => {
      const byId = new Map(nextAssets.map((item) => [item.asset_id, item]));
      const previous = objectsRef.current.filter((item) => byId.has(item.asset_id));
      if (!previous.length) return;
      const currentSession = sessionRef.current;
      const apply = (values: ChartAsset[]) => {
        const replacements = new Map(values.map((item) => [item.asset_id, item]));
        setObjects((current) => current.map((item) => replacements.get(item.asset_id) ?? item));
        values.forEach((value) => {
          const fallbackBaseline = previous.find((item) => item.asset_id === value.asset_id);
          const applyOne = () =>
            setObjects((current) => current.map((item) => (item.asset_id === value.asset_id ? value : item)));
          enqueueSave(
            currentSession,
            async () =>
              persistAssetUpdate(
                currentSession,
                value,
                committedAssetsRef.current.get(value.asset_id) ?? fallbackBaseline,
              ),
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
    [
      committedAssetsRef,
      enqueueSave,
      handleSaveConflict,
      objectsRef,
      persistAssetUpdate,
      record,
      sessionRef,
      setObjects,
    ],
  );

  const update = useCallback((nextAsset: ChartAsset) => updateMany([nextAsset]), [updateMany]);

  const commitMove = useCallback(
    (assetId: string, anchors: ChartAssetAnchor[]) => {
      const current = objectsRef.current.find((item) => item.asset_id === assetId);
      if (!current || sameAnchors(anchors, current.anchors)) return;
      const nextAsset: ChartAsset = { ...current, anchors };
      const previous = current;
      const currentSession = sessionRef.current;
      const apply = (value: ChartAsset) => {
        const applyOne = () =>
          setObjects((items) => items.map((item) => (item.asset_id === value.asset_id ? value : item)));
        applyOne();
        enqueueSave(
          currentSession,
          async () =>
            persistAssetUpdate(currentSession, value, committedAssetsRef.current.get(value.asset_id) ?? previous),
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
    [
      committedAssetsRef,
      enqueueSave,
      handleSaveConflict,
      objectsRef,
      persistAssetUpdate,
      record,
      sessionRef,
      setObjects,
    ],
  );

  const savePreference = useCallback(
    (tool: ChartAssetKind, style: Record<string, unknown>) => {
      const currentSession = sessionRef.current;
      const version = (preferenceVersionsRef.current.get(tool) ?? 0) + 1;
      preferenceVersionsRef.current.set(tool, version);
      setPreferences((current) => [
        { tool, style, updated_at: new Date().toISOString() },
        ...current.filter((item) => item.tool !== tool),
      ]);
      enqueueSave(currentSession, async () => {
        const saved = await saveChartPreference(tool, style);
        if (isActiveSession(currentSession) && preferenceVersionsRef.current.get(tool) === version)
          setPreferences((current) => [saved, ...current.filter((item) => item.tool !== tool)]);
      }, [preferenceSaveKey(tool)]);
    },
    [enqueueSave, isActiveSession, preferenceVersionsRef, sessionRef, setPreferences],
  );

  return { updateMany, update, commitMove, savePreference };
}
