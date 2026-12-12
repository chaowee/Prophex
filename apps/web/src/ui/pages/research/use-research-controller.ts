import { useCallback, useEffect, useRef, useState } from "react";

import type { AnalogPresetId, OutputLanguage, ResearchLensId } from "@/generated/gateway-contracts";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";

import {
  cancelResearchRun,
  deleteResearchDocument,
  fillResearchDailyHistory,
  importExternalResearch,
  listResearchDocuments,
  loadResearchCockpit,
  loadResearchContextBundle,
  loadResearchDocument,
  pollResearchRun,
  startResearchRun,
  syncResearchMacro,
  updateStrategicAnchor,
} from "./research-client";
import type {
  ResearchCockpitResponse,
  ResearchDocument,
  ResearchDocumentSummaryItem,
  ResearchRunStatusResponse,
  StrategicAnchorCard,
} from "./research-types";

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
  const [syncingMacro, setSyncingMacro] = useState(false);
  const [fillingDaily, setFillingDaily] = useState(false);
  const [scanningBreadth, setScanningBreadth] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [updatingAnchor, setUpdatingAnchor] = useState(false);
  const [importingExternal, setImportingExternal] = useState(false);
  const [snapshotDir, setSnapshotDir] = useState<string | null>(null);
  const [runStatus, setRunStatus] = useState<ResearchRunStatusResponse | null>(null);
  const [notice, setNotice] = useState<ResearchNotice | null>(null);
  const pollTimerRef = useRef<number | null>(null);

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

  const clearPoll = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const refreshCockpit = useCallback(
    async (opts: { includeBreadth?: boolean; preset?: AnalogPresetId; days?: 90 | 180 | 365 } = {}) => {
      const targetPreset = opts.preset ?? analogPreset;
      const targetDays = opts.days ?? lookbackDays;
      if (opts.includeBreadth) setScanningBreadth(true);
      else setCockpitLoading(true);
      try {
        const data = await loadResearchCockpit({
          symbol: benchmarkSymbol,
          analog_preset: targetPreset,
          lookback_days: targetDays,
          include_breadth: Boolean(opts.includeBreadth),
        });
        setCockpit(data);
        if (opts.includeBreadth) {
          const br = data.market_breadth;
          if (br.status === "region_restricted") {
            reportFeedback(
              "error",
              t(
                "Binance 合约全市场接口在当前出口受限（HTTP 451），切换至台湾或非受限欧洲节点后可重新扫描；其余本地研究算子不受影响。",
              ),
              "research-breadth",
            );
          } else if (br.status === "rate_limited") {
            reportFeedback(
              "error",
              t("Binance 合约全市场接口触发限流，请稍后再试或切换代理节点后重扫。"),
              "research-breadth",
            );
          } else if (br.status === "upstream_unavailable") {
            reportFeedback(
              "error",
              br.error_detail
                ? t("全市场扫描失败：{detail}（请检查网络出口后重试）。", { detail: br.error_detail })
                : t("全市场扫描失败，请检查网络出口后重试。"),
              "research-breadth",
            );
          }
        }
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "研究态势舱")), "research-cockpit");
      } finally {
        setCockpitLoading(false);
        setScanningBreadth(false);
      }
    },
    [analogPreset, benchmarkSymbol, lookbackDays, reportFeedback, t],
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
    void refreshDocuments();
  }, [refreshCockpit, refreshDocuments]);

  useEffect(() => () => clearPoll(), [clearPoll]);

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

  const openDocument = useCallback(
    async (researchId: string) => {
      setActiveDocLoading(true);
      try {
        const doc = await loadResearchDocument(researchId);
        setActiveDoc(doc);
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "研究备忘录")), "research-open");
      } finally {
        setActiveDocLoading(false);
      }
    },
    [reportFeedback],
  );

  const prevSelectedIdRef = useRef<string | null>(selectedResearchId);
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

  // 全局后台行情预热完成后静默刷新态势舱，使筹码与历史基率立刻就绪。
  const prevMarketDataVersionRef = useRef(marketDataVersion);
  useEffect(() => {
    if (prevMarketDataVersionRef.current === marketDataVersion) return;
    prevMarketDataVersionRef.current = marketDataVersion;
    if (marketDataVersion > 0) {
      void refreshCockpit();
    }
  }, [marketDataVersion, refreshCockpit]);

  const handleSyncMacro = useCallback(
    async (force = false) => {
      setSyncingMacro(true);
      try {
        const res = await syncResearchMacro(benchmarkSymbol, { force });
        await refreshCockpit();
        const blocked = res.sources.filter((s) => s.health === "region_restricted").map((s) => s.source.toUpperCase());
        if (blocked.length > 0) {
          reportFeedback(
            "warning",
            t(
              "宏观数据已同步；{sources} 在当前出口受地区限制（建议切至台湾或非受限欧洲节点后刷新），其余源正常可用。",
              {
                sources: blocked.join(", "),
              },
            ),
            "research-sync",
          );
        } else {
          reportFeedback("success", t("宏观与期权缓存已更新。"), "research-sync");
        }
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "同步宏观数据")), "research-sync");
      } finally {
        setSyncingMacro(false);
      }
    },
    [benchmarkSymbol, refreshCockpit, reportFeedback, t],
  );

  const handleFillDailyHistory = useCallback(async () => {
    setFillingDaily(true);
    try {
      const res = await fillResearchDailyHistory(benchmarkSymbol);
      if (res.status === "upstream_unavailable") {
        reportFeedback("warning", res.detail ?? t("日线全历史补齐失败。"), "research-fill");
      } else {
        reportFeedback(
          "success",
          t("{symbol} 本地 1D 历史已就绪（共 {days} 天）。", {
            symbol: res.symbol,
            days: res.history_days_covered,
          }),
          "research-fill",
        );
        await refreshCockpit();
      }
    } catch (err) {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "补齐日线历史")), "research-fill");
    } finally {
      setFillingDaily(false);
    }
  }, [benchmarkSymbol, refreshCockpit, reportFeedback, t]);

  const handleStartRun = useCallback(
    async (lens: ResearchLensId, question?: string) => {
      clearPoll();
      setNotice(null);
      try {
        const initial = await startResearchRun({
          lens,
          symbol: focusSymbol,
          question: question?.trim() || null,
          analog_preset: analogPreset,
          lookback_days: lookbackDays,
          web_enabled: webEnabled,
          output_language: language,
        });
        setRunStatus(initial);
        pollTimerRef.current = window.setInterval(() => {
          void pollResearchRun(initial.run_id)
            .then(async (next) => {
              setRunStatus(next);
              if (next.status === "completed" && next.research_id) {
                clearPoll();
                await refreshDocuments();
                await openDocument(next.research_id);
                await refreshCockpit();
              } else if (next.status === "failed" || next.status === "cancelled") {
                clearPoll();
                if (next.error) reportFeedback("error", next.error, "research-run");
              }
            })
            .catch(() => {
              clearPoll();
            });
        }, 1200);
      } catch (err) {
        reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "启动研究")), "research-run");
      }
    },
    [
      analogPreset,
      clearPoll,
      focusSymbol,
      language,
      lookbackDays,
      openDocument,
      refreshCockpit,
      refreshDocuments,
      reportFeedback,
      webEnabled,
    ],
  );

  const handleCancelRun = useCallback(async () => {
    if (!runStatus || runStatus.status !== "running") return;
    clearPoll();
    try {
      const next = await cancelResearchRun(runStatus.run_id);
      setRunStatus(next);
    } catch (err) {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "取消研究")), "research-run");
    }
  }, [clearPoll, reportFeedback, runStatus]);

  const handleToggleAnchor = useCallback(
    async (anchorId: string, nextActive: boolean, patch?: { title?: string; invalidation_price?: string | null }) => {
      setUpdatingAnchor(true);
      try {
        const wasActive = Boolean(activeDoc?.anchor?.anchor_id === anchorId && activeDoc.anchor.is_active);
        const updated = await updateStrategicAnchor(anchorId, {
          is_active: nextActive,
          ...patch,
        });
        setActiveDoc((prev) => (prev ? { ...prev, anchor: updated } : prev));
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
        await navigator.clipboard.writeText(bundle.markdown);
        reportFeedback(
          "success",
          t("已复制完整确定性事实包与导入规范，同步落盘至 {dir}", { dir: bundle.snapshot_dir }),
          "research-bundle",
        );
      } else {
        reportFeedback("info", t("最新战略事实快照已落盘至 {dir}", { dir: bundle.snapshot_dir }), "research-bundle");
      }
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

  return {
    focusSymbol,
    setFocusSymbol,
    benchmarkSymbol,
    lookbackDays,
    setLookbackDays: (days: 90 | 180 | 365) => {
      setLookbackDays(days);
      void refreshCockpit({ days });
    },
    cockpit,
    cockpitLoading,
    documents,
    activeDoc,
    activeDocLoading,
    setActiveDoc,
    analogPreset,
    setAnalogPreset: (preset: AnalogPresetId) => {
      setAnalogPreset(preset);
      void refreshCockpit({ preset });
    },
    webEnabled,
    setWebEnabled,
    syncingMacro,
    fillingDaily,
    scanningBreadth,
    deletingId,
    updatingAnchor,
    importingExternal,
    snapshotDir,
    runStatus,
    notice,
    dismissNotice: () => setNotice(null),
    refreshCockpit,
    openDocument,
    handleDeleteDocument,
    handleSyncMacro,
    handleFillDailyHistory,
    handleStartRun,
    handleCancelRun,
    handleToggleAnchor,
    handleCopyExternalBundle,
    handleImportExternal,
  };
}
