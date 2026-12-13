import { useCallback, useEffect, useRef, useState } from "react";

import type {
  AnalogPresetId,
  OutputLanguage,
  ResearchLensId,
  ResearchSyncJobKind,
} from "@/generated/gateway-contracts";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT, zhKey } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";

import {
  deleteResearchDocument,
  importExternalResearch,
  listResearchDocuments,
  loadResearchCockpit,
  loadResearchContextBundle,
  loadResearchDocument,
  updateStrategicAnchor,
} from "./research-client";
import { describeResearchSyncOutcome } from "./research-cockpit-model";
import type {
  ResearchCockpitResponse,
  ResearchDocument,
  ResearchDocumentSummaryItem,
  ResearchSyncJob,
  StrategicAnchorCard,
} from "./research-types";
import { useResearchRunPolling } from "./use-research-run-polling";
import { useResearchSyncJob } from "./use-research-sync-job";

export interface ResearchNotice {
  tone: "info" | "success" | "warning" | "error";
  text: string;
}

export interface ResearchSidebarSyncPayload {
  documents: ResearchDocumentSummaryItem[];
  activeDocId: string | null;
  activeAnchor: StrategicAnchorCard | null;
  onDeleteDocument?: (researchId: string) => void;
}

function isAbortError(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { name?: unknown }).name === "AbortError";
}

export function useResearchController({
  language,
  selectedResearchId = null,
  marketDataVersion = 0,
  onSidebarSync,
}: {
  language: OutputLanguage;
  selectedResearchId?: string | null;
  marketDataVersion?: number;
  onSidebarSync?: (payload: ResearchSidebarSyncPayload) => void;
}) {
  const t = useT();
  const notify = useOptionalNotify();
  const [focusSymbol, setFocusSymbol] = useState<string | null>(null);
  const benchmarkSymbol = focusSymbol ?? "BTCUSDT";
  const [lookbackDays, setLookbackDays] = useState<90 | 180 | 365>(180);
  const [cockpit, setCockpit] = useState<ResearchCockpitResponse | null>(null);
  const [cockpitLoading, setCockpitLoading] = useState(false);
  const [documents, setDocuments] = useState<ResearchDocumentSummaryItem[]>([]);
  const [activeDoc, setActiveDoc] = useState<ResearchDocument | null>(null);
  const [activeDocLoading, setActiveDocLoading] = useState(false);
  const [analogPreset, setAnalogPreset] = useState<AnalogPresetId>("extreme_oversold_volume");
  const [webEnabled, setWebEnabled] = useState(true);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [updatingAnchor, setUpdatingAnchor] = useState(false);
  const [importingExternal, setImportingExternal] = useState(false);
  const [snapshotDir, setSnapshotDir] = useState<string | null>(null);
  const [notice, setNotice] = useState<ResearchNotice | null>(null);

  const refreshSeqRef = useRef(0);
  const refreshAbortRef = useRef<AbortController | null>(null);
  const openDocSeqRef = useRef(0);
  const syncJobActiveRef = useRef(false);

  const reportFeedback = useCallback(
    (tone: ResearchNotice["tone"], text: string, key = "research-action") => {
      if (notify) {
        if (tone === "error" || tone === "warning") {
          notify.error(text, { key, scope: "research" });
        } else {
          notify.success(text, { key, scope: "research" });
        }
        return;
      }
      setNotice({ tone, text });
    },
    [notify],
  );

  const refreshCockpit = useCallback(
    async (opts: { preset?: AnalogPresetId; days?: 90 | 180 | 365 } = {}) => {
      const targetPreset = opts.preset ?? analogPreset;
      const targetDays = opts.days ?? lookbackDays;
      const seq = ++refreshSeqRef.current;
      refreshAbortRef.current?.abort();
      const controller = new AbortController();
      refreshAbortRef.current = controller;
      setCockpitLoading(true);
      try {
        const data = await loadResearchCockpit(
          {
            symbol: benchmarkSymbol,
            analog_preset: targetPreset,
            lookback_days: targetDays,
          },
          { signal: controller.signal },
        );
        if (seq !== refreshSeqRef.current || controller.signal.aborted) return;
        setCockpit(data);
      } catch (err) {
        if (seq !== refreshSeqRef.current || controller.signal.aborted || isAbortError(err)) return;
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "研究态势舱")), "research-cockpit");
      } finally {
        if (seq === refreshSeqRef.current) {
          setCockpitLoading(false);
        }
      }
    },
    [analogPreset, benchmarkSymbol, lookbackDays, reportFeedback],
  );

  const refreshDocuments = useCallback(async () => {
    try {
      const items = await listResearchDocuments();
      setDocuments(items);
    } catch (err) {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "研究列表")), "research-docs");
    }
  }, [reportFeedback]);

  useEffect(() => {
    void refreshCockpit();
  }, [refreshCockpit]);

  useEffect(() => {
    void refreshDocuments();
  }, [refreshDocuments]);

  useEffect(
    () => () => {
      refreshAbortRef.current?.abort();
      refreshAbortRef.current = null;
    },
    [],
  );

  const openDocument = useCallback(
    async (researchId: string) => {
      const seq = ++openDocSeqRef.current;
      setActiveDocLoading(true);
      try {
        const doc = await loadResearchDocument(researchId);
        if (seq !== openDocSeqRef.current) return;
        setActiveDoc(doc);
      } catch (err) {
        if (seq !== openDocSeqRef.current) return;
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "研究备忘录")), "research-open");
      } finally {
        if (seq === openDocSeqRef.current) {
          setActiveDocLoading(false);
        }
      }
    },
    [reportFeedback],
  );

  const handleSyncTerminal = useCallback(
    async (finished: ResearchSyncJob) => {
      await refreshCockpit();
      const feedback = describeResearchSyncOutcome(finished, t);
      if (feedback) reportFeedback(feedback.tone, feedback.text, feedback.key);
    },
    [refreshCockpit, reportFeedback, t],
  );

  const syncSubjectForKind = (kind: ResearchSyncJobKind): string =>
    kind === "macro" ? zhKey("同步宏观数据") : kind === "breadth" ? zhKey("扫描全市场广度") : zhKey("补齐日线历史");

  const sync = useResearchSyncJob({
    onTerminal: handleSyncTerminal,
    onAdopted: () => {
      reportFeedback("info", t("已有同步任务正在运行，已接管当前进度。"), "research-sync");
    },
    onLost: () => {
      reportFeedback("warning", t("同步任务已中断（网关可能已重启），请重新发起。"), "research-sync");
      void refreshCockpit();
    },
    onStartError: (err, kind) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, syncSubjectForKind(kind))), "research-sync");
    },
    onCancelError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "取消同步任务")), "research-sync");
    },
  });
  syncJobActiveRef.current = sync.isActive;

  const runPolling = useResearchRunPolling({
    onCompleted: async (researchId) => {
      await refreshDocuments();
      await openDocument(researchId);
      await refreshCockpit();
    },
    onErrorMessage: (message) => {
      reportFeedback("error", message, "research-run");
    },
    onStartError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "启动研究")), "research-run");
    },
    onCancelError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "取消研究")), "research-run");
    },
    onLost: () => {
      reportFeedback("warning", t("研报任务已丢失（网关可能已重启），请重新发起。"), "research-run");
    },
  });

  const handleDeleteDocument = useCallback(
    async (researchId: string): Promise<boolean> => {
      setDeletingId(researchId);
      try {
        await deleteResearchDocument(researchId);
        if (activeDoc?.research_id === researchId) setActiveDoc(null);
        await refreshDocuments();
        await refreshCockpit();
        reportFeedback("success", t("已删除战略研报。"), "research-delete");
        return true;
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "删除研究")), "research-delete");
        return false;
      } finally {
        setDeletingId(null);
      }
    },
    [activeDoc?.research_id, refreshCockpit, refreshDocuments, reportFeedback, t],
  );

  useEffect(() => {
    onSidebarSync?.({
      documents,
      activeDocId: activeDoc?.research_id ?? null,
      activeAnchor: cockpit?.active_anchor ?? null,
    });
  }, [activeDoc?.research_id, cockpit?.active_anchor, documents, onSidebarSync]);

  // 初次挂载即响应非空 selectedResearchId，避免从其他页切回研究页时选中研报丢失。
  const prevSelectedIdRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (prevSelectedIdRef.current === selectedResearchId) return;
    prevSelectedIdRef.current = selectedResearchId;
    if (selectedResearchId === null) {
      setActiveDoc(null);
      return;
    }
    if (activeDoc?.research_id !== selectedResearchId) {
      void openDocument(selectedResearchId);
    }
  }, [activeDoc?.research_id, openDocument, selectedResearchId]);

  // 全局后台行情预热完成后静默刷新态势舱；同步任务运行期间跳过，任务结束时统一刷新一次。
  const prevMarketDataVersionRef = useRef(marketDataVersion);
  useEffect(() => {
    if (prevMarketDataVersionRef.current === marketDataVersion) return;
    prevMarketDataVersionRef.current = marketDataVersion;
    if (marketDataVersion > 0 && !syncJobActiveRef.current) {
      void refreshCockpit();
    }
  }, [marketDataVersion, refreshCockpit]);

  const handleSyncMacro = useCallback(
    async (force = false) => {
      await sync.startJob({ kind: "macro", symbol: benchmarkSymbol, force });
    },
    [benchmarkSymbol, sync],
  );

  const handleScanBreadth = useCallback(async () => {
    await sync.startJob({ kind: "breadth", symbol: benchmarkSymbol, force: true });
  }, [benchmarkSymbol, sync]);

  const handleFillDailyHistory = useCallback(async () => {
    await sync.startJob({ kind: "daily_history", symbol: benchmarkSymbol, force: false });
  }, [benchmarkSymbol, sync]);

  const handleStartRun = useCallback(
    async (lens: ResearchLensId, question?: string) => {
      setNotice(null);
      await runPolling.startRun({
        lens,
        symbol: focusSymbol,
        question: question?.trim() || null,
        analog_preset: analogPreset,
        lookback_days: lookbackDays,
        web_enabled: webEnabled,
        output_language: language,
      });
    },
    [analogPreset, focusSymbol, language, lookbackDays, runPolling, webEnabled],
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
            updated.guardrail_reason ?? t("该基线卡已触及机械失效红线，未能激活。"),
            "research-anchor",
          );
        } else if (wasActive && updated.is_active) {
          reportFeedback("success", t("战略证伪价已更新并完成红线校验。"), "research-anchor");
        } else {
          reportFeedback(
            "success",
            updated.is_active ? t("战略基线卡已设为当前生效，将按角色隔离注入战术分析。") : t("已停用该战略基线卡。"),
            "research-anchor",
          );
        }
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "更新战略基线")), "research-anchor");
      } finally {
        setUpdatingAnchor(false);
      }
    },
    [activeDoc?.anchor?.anchor_id, activeDoc?.anchor?.is_active, refreshCockpit, refreshDocuments, reportFeedback, t],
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
            t("已复制完整确定性事实包与导入规范，同步落盘至 {dir}", { dir: bundle.snapshot_dir }),
            "research-bundle",
          );
          return;
        } catch {
          reportFeedback(
            "info",
            t("最新战略事实快照已落盘至 {dir}（剪贴板写入受限）", { dir: bundle.snapshot_dir }),
            "research-bundle",
          );
          return;
        }
      }
      reportFeedback("info", t("最新战略事实快照已落盘至 {dir}", { dir: bundle.snapshot_dir }), "research-bundle");
    } catch (err) {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "导出事实包")), "research-bundle");
    }
  }, [analogPreset, focusSymbol, lookbackDays, reportFeedback, t]);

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
        reportFeedback("error", t("JSON 格式无效，请粘贴外部 SOTA 返回的完整 JSON 对象。"), "research-import");
        return false;
      }
      setImportingExternal(true);
      try {
        const doc = await importExternalResearch(parsed);
        await refreshDocuments();
        await refreshCockpit();
        setActiveDoc(doc);
        reportFeedback("success", t("已导入外部 SOTA 研报「{title}」。", { title: doc.title }), "research-import");
        return true;
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "导入外部研报")), "research-import");
        return false;
      } finally {
        setImportingExternal(false);
      }
    },
    [refreshCockpit, refreshDocuments, reportFeedback, t],
  );

  const syncingMacro = sync.isActive && sync.job?.kind === "macro";
  const scanningBreadth = sync.isActive && sync.job?.kind === "breadth";
  const fillingDaily = sync.isActive && sync.job?.kind === "daily_history";

  return {
    focusSymbol,
    setFocusSymbol,
    benchmarkSymbol,
    lookbackDays,
    setLookbackDays,
    cockpit,
    cockpitLoading,
    documents,
    activeDoc,
    activeDocLoading,
    setActiveDoc,
    analogPreset,
    setAnalogPreset,
    webEnabled,
    setWebEnabled,
    syncJob: sync.job,
    syncJobActive: sync.isActive,
    syncCancelling: sync.cancelling,
    syncPollError: sync.pollError,
    syncingMacro,
    fillingDaily,
    scanningBreadth,
    deletingId,
    updatingAnchor,
    importingExternal,
    snapshotDir,
    runStatus: runPolling.runStatus,
    startingRun: runPolling.startingRun,
    cancellingRun: runPolling.cancellingRun,
    runPollError: runPolling.pollError,
    notice,
    dismissNotice: () => setNotice(null),
    refreshCockpit,
    openDocument,
    handleDeleteDocument,
    handleSyncMacro,
    handleScanBreadth,
    handleFillDailyHistory,
    handleCancelSyncJob: sync.cancelJob,
    handleStartRun,
    handleCancelRun: runPolling.cancelRun,
    handleToggleAnchor,
    handleCopyExternalBundle,
    handleImportExternal,
  };
}
