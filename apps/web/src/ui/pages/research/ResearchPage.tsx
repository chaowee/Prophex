import { useCallback, useEffect, useRef, useState } from "react";

import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { ConfirmDialog } from "@/ui/primitives/confirm/ConfirmDialog";

import { ResearchCockpitView } from "./ResearchCockpitView";
import { ResearchExternalAiModal } from "./ResearchExternalAiModal";
import { ResearchMemoView } from "./ResearchMemoView";
import { useResearchController, type ResearchSidebarSyncPayload } from "./use-research-controller";

export interface ResearchPageProps {
  watchlistSymbols?: string[];
  selectedResearchId?: string | null;
  marketRuntimeAlert?: string | null;
  marketLiveReady?: boolean;
  marketDataVersion?: number;
  showColdWarmupStrip?: boolean;
  coldSymbols?: readonly string[];
  marketDataJobRunning?: boolean;
  startingQuickWarmup?: boolean;
  onQuickWarmup?: (symbols?: readonly string[]) => void;
  onDismissWarmup?: () => void;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
  onSidebarSync?: (payload: ResearchSidebarSyncPayload) => void;
  onAddAndInspectSymbol?: (sym: string) => void;
  onInspectSymbol?: (sym: string) => void;
  onAskInChat?: (researchId: string, symbol: string | null) => void;
}

export function ResearchPage({
  watchlistSymbols = [],
  selectedResearchId = null,
  marketRuntimeAlert = null,
  marketLiveReady = false,
  marketDataVersion = 0,
  showColdWarmupStrip = false,
  coldSymbols = [],
  marketDataJobRunning = false,
  startingQuickWarmup = false,
  onQuickWarmup,
  onDismissWarmup,
  onOpenMarketData,
  onSidebarSync,
  onAddAndInspectSymbol,
  onInspectSymbol,
  onAskInChat,
}: ResearchPageProps) {
  const t = useT();
  const language = useUiLanguage();
  const [importOpen, setImportOpen] = useState(false);
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const mainRef = useRef<HTMLDivElement | null>(null);
  const deleteReturnFocusRef = useRef<HTMLElement | null>(null);

  const requestDeleteDocument = useCallback((researchId: string) => {
    deleteReturnFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPendingDeleteId(researchId);
  }, []);

  const handleControllerSidebarSync = useCallback(
    (payload: ResearchSidebarSyncPayload) => {
      onSidebarSync?.({
        ...payload,
        onDeleteDocument: requestDeleteDocument,
      });
    },
    [onSidebarSync, requestDeleteDocument],
  );

  const ctrl = useResearchController({
    language,
    selectedResearchId,
    marketDataVersion,
    onSidebarSync: handleControllerSidebarSync,
  });

  useEffect(() => {
    if (pendingDeleteId && !ctrl.documents.some((item) => item.research_id === pendingDeleteId)) {
      if (ctrl.activeDoc?.research_id !== pendingDeleteId) {
        setPendingDeleteId(null);
      }
    }
  }, [ctrl.activeDoc?.research_id, ctrl.documents, pendingDeleteId]);

  const pendingDocSummary = pendingDeleteId
    ? (ctrl.documents.find((item) => item.research_id === pendingDeleteId) ?? null)
    : null;
  const pendingTitle =
    pendingDocSummary?.title ??
    (ctrl.activeDoc?.research_id === pendingDeleteId ? ctrl.activeDoc.title : (pendingDeleteId ?? ""));
  const pendingHasActiveAnchor = Boolean(
    pendingDocSummary?.anchor_active ||
    (ctrl.activeDoc?.research_id === pendingDeleteId && ctrl.activeDoc.anchor?.is_active),
  );
  const pendingScope = pendingDocSummary?.symbol ?? ctrl.activeDoc?.symbol ?? t("全市场");
  const pendingUpdated = pendingDocSummary?.updated_at ?? ctrl.activeDoc?.updated_at ?? null;
  const deleteDetails = [
    ...(pendingTitle ? [{ label: t("研报标题"), value: pendingTitle }] : []),
    { label: t("研究视角"), value: pendingScope },
    ...(pendingUpdated ? [{ label: t("更新时间"), value: formatTimestampOrDash(pendingUpdated) }] : []),
  ];
  const isRunning = ctrl.runStatus?.status === "running";

  return (
    <div className="research-studio" data-testid="research-page">
      <div className="research-studio__main" ref={mainRef} tabIndex={-1}>
        {ctrl.notice ? (
          <div
            className={`research-notice research-notice--${ctrl.notice.tone}`}
            role={ctrl.notice.tone === "error" ? "alert" : "status"}
          >
            <span>{ctrl.notice.text}</span>
            <Button size="dense" variant="quiet" onClick={ctrl.dismissNotice}>
              {t("关闭")}
            </Button>
          </div>
        ) : null}

        {isRunning && ctrl.runStatus ? (
          <div className="research-run-banner" role="status">
            <span className="shimmer-text">
              {t("正在生成研究备忘录：{detail}", { detail: ctrl.runStatus.detail ?? ctrl.runStatus.stage })}
            </span>
            <Button size="dense" variant="quiet" onClick={() => void ctrl.handleCancelRun()}>
              {t("取消研究")}
            </Button>
          </div>
        ) : null}

        <div className="research-studio__canvas">
          {ctrl.activeDocLoading && !ctrl.activeDoc ? (
            <p className="research-cockpit__loading shimmer-text" role="status">
              {t("正在读取战略研报…")}
            </p>
          ) : ctrl.activeDoc ? (
            <ResearchMemoView
              doc={ctrl.activeDoc}
              updatingAnchor={ctrl.updatingAnchor}
              onBackToCockpit={() => ctrl.setActiveDoc(null)}
              onDelete={requestDeleteDocument}
              onAskInChat={onAskInChat}
              onToggleAnchor={(anchorId, nextActive, patch) =>
                void ctrl.handleToggleAnchor(anchorId, nextActive, patch)
              }
              onInspectSymbol={onInspectSymbol}
            />
          ) : (
            <ResearchCockpitView
              focusSymbol={ctrl.focusSymbol}
              onFocusSymbolChange={ctrl.setFocusSymbol}
              watchlistSymbols={watchlistSymbols}
              marketRuntimeAlert={marketRuntimeAlert}
              cockpit={ctrl.cockpit}
              loading={ctrl.cockpitLoading}
              analogPreset={ctrl.analogPreset}
              onAnalogPresetChange={ctrl.setAnalogPreset}
              lookbackDays={ctrl.lookbackDays}
              onLookbackDaysChange={ctrl.setLookbackDays}
              webEnabled={ctrl.webEnabled}
              onWebEnabledChange={ctrl.setWebEnabled}
              syncingMacro={ctrl.syncingMacro}
              fillingDaily={ctrl.fillingDaily}
              scanningBreadth={ctrl.scanningBreadth}
              isRunning={isRunning}
              onSyncMacro={() => void ctrl.handleSyncMacro(true)}
              onFillDailyHistory={() => void ctrl.handleFillDailyHistory()}
              onScanBreadth={() => void ctrl.refreshCockpit({ includeBreadth: true })}
              onStartRun={(lens, question) => void ctrl.handleStartRun(lens, question)}
              onCopyExternalBundle={() => void ctrl.handleCopyExternalBundle()}
              onOpenImportModal={() => setImportOpen(true)}
              onAddAndInspectSymbol={onAddAndInspectSymbol}
              warmup={{
                marketLiveReady,
                showGlobalColdStrip: showColdWarmupStrip,
                coldSymbols,
                jobRunning: marketDataJobRunning,
                startingQuickWarmup,
                onQuickWarmup,
                onDismissGlobal: onDismissWarmup,
                onOpenMarketData,
              }}
            />
          )}
        </div>
      </div>

      <ResearchExternalAiModal
        open={importOpen}
        onOpenChange={setImportOpen}
        importing={ctrl.importingExternal}
        snapshotDir={ctrl.snapshotDir}
        onCopyBundle={() => void ctrl.handleCopyExternalBundle()}
        onImport={ctrl.handleImportExternal}
      />

      <ConfirmDialog
        open={pendingDeleteId !== null}
        title={t("删除战略研报")}
        description={
          pendingHasActiveAnchor
            ? t("删除后无法恢复，且本篇关联的当前生效战略基线也会一并停用并移除。")
            : t("删除后无法恢复，研报正文与关联战略基线将从本机移除。")
        }
        details={deleteDetails}
        confirmLabel={t("确认删除")}
        busyLabel={t("正在删除…")}
        busy={pendingDeleteId !== null && ctrl.deletingId === pendingDeleteId}
        returnFocusRef={deleteReturnFocusRef}
        onAfterClose={() => {
          if (deleteReturnFocusRef.current && !deleteReturnFocusRef.current.isConnected) {
            mainRef.current?.focus();
          }
        }}
        onClose={() => setPendingDeleteId(null)}
        onConfirm={() => {
          if (!pendingDeleteId) return;
          void ctrl.handleDeleteDocument(pendingDeleteId).then((ok) => {
            if (ok) setPendingDeleteId(null);
          });
        }}
      />
    </div>
  );
}
