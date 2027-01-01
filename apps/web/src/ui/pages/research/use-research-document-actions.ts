import { useCallback, type Dispatch, type SetStateAction } from "react";

import type { AnalogPresetId } from "@/generated/gateway-contracts";
import { gatewayErrorFact, keyFact, type ErrorFact } from "@/ui/lib/gateway-client";
import {
  deleteResearchDocument,
  importExternalResearch,
  loadResearchContextBundle,
  updateStrategicAnchor,
} from "@/ui/domains/research/research-client";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";
import type { ResearchNotice } from "./research-controller-types";

export function useResearchDocumentActions({
  activeDoc,
  setActiveDoc,
  focusSymbol,
  analogPreset,
  lookbackDays,
  refreshDocuments,
  refreshCockpit,
  reportFeedback,
  setDeletingId,
  setUpdatingAnchor,
  setImportingExternal,
  setSnapshotDir,
}: {
  activeDoc: ResearchDocument | null;
  setActiveDoc: Dispatch<SetStateAction<ResearchDocument | null>>;
  focusSymbol: string | null;
  analogPreset: AnalogPresetId;
  lookbackDays: 90 | 180 | 365;
  refreshDocuments: () => Promise<void>;
  refreshCockpit: (opts?: { preset?: AnalogPresetId; days?: 90 | 180 | 365 }) => Promise<void>;
  reportFeedback: (tone: ResearchNotice["tone"], message: string | ErrorFact, key?: string) => void;
  setDeletingId: Dispatch<SetStateAction<string | null>>;
  setUpdatingAnchor: Dispatch<SetStateAction<boolean>>;
  setImportingExternal: Dispatch<SetStateAction<boolean>>;
  setSnapshotDir: Dispatch<SetStateAction<string | null>>;
}) {
  const handleDeleteDocument = useCallback(
    async (researchId: string): Promise<boolean> => {
      setDeletingId(researchId);
      try {
        await deleteResearchDocument(researchId);
        if (activeDoc?.research_id === researchId) setActiveDoc(null);
        await refreshDocuments();
        await refreshCockpit();
        reportFeedback("success", keyFact("已删除战略研报。"), "research-delete");
        return true;
      } catch (err) {
        reportFeedback("error", gatewayErrorFact(err, "删除研究"), "research-delete");
        return false;
      } finally {
        setDeletingId(null);
      }
    },
    [activeDoc?.research_id, refreshCockpit, refreshDocuments, reportFeedback, setActiveDoc, setDeletingId],
  );

  const handleToggleAnchor = useCallback(
    async (anchorId: string, nextActive: boolean, patch?: { title?: string; invalidation_price?: string | null }) => {
      setUpdatingAnchor(true);
      try {
        const wasActive = Boolean(activeDoc?.anchor?.anchor_id === anchorId && activeDoc.anchor.is_active);
        const updated = await updateStrategicAnchor(anchorId, {
          is_active: nextActive,
          ...patch,
        });
        setActiveDoc((prev) => (prev?.anchor?.anchor_id === anchorId ? { ...prev, anchor: updated } : prev));
        await refreshCockpit();
        await refreshDocuments();
        if (nextActive && !updated.is_active) {
          reportFeedback(
            "warning",
            updated.guardrail_reason ?? keyFact("该基线卡已触及机械失效红线，未能激活。"),
            "research-anchor",
          );
        } else if (wasActive && updated.is_active) {
          reportFeedback("success", keyFact("战略证伪价已更新并完成红线校验。"), "research-anchor");
        } else {
          reportFeedback(
            "success",
            updated.is_active
              ? keyFact("战略基线卡已设为当前生效，将按角色隔离注入战术分析。")
              : keyFact("已停用该战略基线卡。"),
            "research-anchor",
          );
        }
      } catch (err) {
        reportFeedback("error", gatewayErrorFact(err, "更新战略基线"), "research-anchor");
      } finally {
        setUpdatingAnchor(false);
      }
    },
    [
      activeDoc?.anchor?.anchor_id,
      activeDoc?.anchor?.is_active,
      refreshCockpit,
      refreshDocuments,
      reportFeedback,
      setActiveDoc,
      setUpdatingAnchor,
    ],
  );

  const handleCopyExternalBundle = useCallback(async () => {
    try {
      const bundle = await loadResearchContextBundle({
        symbol: focusSymbol,
        analog_preset: analogPreset,
        lookback_days: lookbackDays,
      });
      setSnapshotDir(bundle.snapshot_dir);
      if (navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(bundle.markdown);
          reportFeedback(
            "success",
            keyFact("已复制完整确定性事实包与导入规范，同步落盘至 {dir}", { dir: bundle.snapshot_dir }),
            "research-bundle",
          );
          return;
        } catch {
          reportFeedback(
            "info",
            keyFact("最新战略事实快照已落盘至 {dir}（剪贴板写入受限）", { dir: bundle.snapshot_dir }),
            "research-bundle",
          );
          return;
        }
      }
      reportFeedback(
        "info",
        keyFact("最新战略事实快照已落盘至 {dir}", { dir: bundle.snapshot_dir }),
        "research-bundle",
      );
    } catch (err) {
      reportFeedback("error", gatewayErrorFact(err, "导出事实包"), "research-bundle");
    }
  }, [analogPreset, focusSymbol, lookbackDays, reportFeedback, setSnapshotDir]);

  const handleImportExternal = useCallback(
    async (rawJson: string, activateAnchor: boolean): Promise<boolean> => {
      let parsed: Record<string, unknown>;
      try {
        const cleaned = rawJson
          .trim()
          .replace(/^```(?:json)?\s*/i, "")
          .replace(/\s*```$/, "");
        const value: unknown = JSON.parse(cleaned);
        if (!value || typeof value !== "object" || Array.isArray(value)) {
          throw new Error("not_object");
        }
        parsed = { ...(value as Record<string, unknown>) };
        if (activateAnchor) parsed.activate_anchor = true;
      } catch {
        reportFeedback("error", keyFact("JSON 格式无效，请粘贴外部 SOTA 返回的完整 JSON 对象。"), "research-import");
        return false;
      }
      setImportingExternal(true);
      try {
        const doc = await importExternalResearch(parsed);
        await refreshDocuments();
        await refreshCockpit();
        setActiveDoc(doc);
        reportFeedback(
          "success",
          keyFact("已导入外部 SOTA 研报「{title}」。", { title: doc.title }),
          "research-import",
        );
        return true;
      } catch (err) {
        reportFeedback("error", gatewayErrorFact(err, "导入外部研报"), "research-import");
        return false;
      } finally {
        setImportingExternal(false);
      }
    },
    [refreshCockpit, refreshDocuments, reportFeedback, setActiveDoc, setImportingExternal],
  );

  return { handleDeleteDocument, handleToggleAnchor, handleCopyExternalBundle, handleImportExternal };
}
