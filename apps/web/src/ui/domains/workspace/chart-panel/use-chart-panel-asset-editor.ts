import { keyFact, type MessageFact } from "@/ui/lib/gateway-client";
import { useCallback, useMemo, useState } from "react";

import type { ChartAssetEditPatch } from "./chart-object-editor-modal";
import type { ChartAsset } from "./chart-types";

export function useChartPanelAssetEditor({
  assets,
  selectedAsset,
  onUpdateAsset,
  setNotice,
}: {
  assets: ChartAsset[];
  selectedAsset: ChartAsset | null;
  onUpdateAsset?: (asset: ChartAsset) => void;
  setNotice: (notice: MessageFact | null) => void;
}) {
  const [editorAssetId, setEditorAssetId] = useState<string | null>(null);

  const closeAssetEditor = useCallback(() => setEditorAssetId(null), []);

  const editorAsset = useMemo(
    () => assets.find((item) => item.asset_id === editorAssetId) ?? null,
    [editorAssetId, assets],
  );

  const openAssetEditor = useCallback(() => {
    if (!selectedAsset) return;
    if (selectedAsset.style.locked === true) {
      setNotice(keyFact("图层已锁定，请先解锁后编辑。"));
      return;
    }
    setEditorAssetId(selectedAsset.asset_id);
  }, [selectedAsset, setNotice]);

  const submitAssetEditor = useCallback(
    (patch: ChartAssetEditPatch) => {
      const target = editorAsset;
      if (!target) return;
      if (target.style.locked === true) {
        setEditorAssetId(null);
        setNotice(keyFact("图层已锁定，请先解锁后编辑。"));
        return;
      }
      const nextAnchors = patch.anchorPrices
        ? target.anchors.map((anchor, index) =>
            patch.anchorPrices![index] !== undefined ? { ...anchor, price: patch.anchorPrices![index]! } : anchor,
          )
        : target.anchors;
      onUpdateAsset?.({
        ...target,
        anchors: nextAnchors,
        note: patch.note?.trim() ? patch.note : null,
        style: { ...target.style, color: patch.color, lineType: patch.lineType },
        ...(patch.visibilityMode
          ? {
              visibility_mode: patch.visibilityMode,
              visibility_timeframes:
                patch.visibilityMode === "timeframe_restricted" ? (patch.visibilityTimeframes ?? []) : [],
            }
          : {}),
      });
      setEditorAssetId(null);
      setNotice(keyFact("图层已更新"));
    },
    [editorAsset, onUpdateAsset, setNotice],
  );

  return { editorAsset, openAssetEditor, closeAssetEditor, submitAssetEditor };
}
