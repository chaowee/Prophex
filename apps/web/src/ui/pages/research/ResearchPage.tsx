import { useCallback, useEffect, useRef, useState } from "react";

import type { GlobalResearchRuntime } from "@/ui/domains/research/research-runtime-contract";
import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { ConfirmDialog } from "@/ui/primitives/confirm/ConfirmDialog";

import { ResearchCockpitView } from "./ResearchCockpitView";
import { ResearchExternalAiModal } from "./ResearchExternalAiModal";
import { ResearchMemoView } from "./ResearchMemoView";
import { ResearchStatusBanners } from "./ResearchStatusBanners";
import type { ResearchSidebarSyncPayload } from "./research-controller-types";
import { useResearchController } from "./use-research-controller";
import { useResearchRuntime } from "./use-research-runtime";

interface ResearchPageProps {
  watchlistSymbols?: string[];
  selectedResearchId?: string | null;
  marketRuntimeAlert?: string | null;
  marketLiveReady?: boolean;
  marketDataVersion?: number;
  researchRuntime?: GlobalResearchRuntime;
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

export function ResearchPage(props: ResearchPageProps) {
  if (props.researchRuntime) {
    return <ResearchPageBody {...props} researchRuntime={props.researchRuntime} />;
  }
  return <ResearchPageStandalone {...props} />;
}

function ResearchPageStandalone(props: Omit<ResearchPageProps, "researchRuntime">) {
  const runtime = useResearchRuntime({ enabled: true });
  return <ResearchPageBody {...props} researchRuntime={runtime} />;
}

function ResearchPageBody({
  watchlistSymbols = [],
  selectedResearchId = null,
  marketRuntimeAlert = null,
  marketLiveReady = false,
  marketDataVersion = 0,
  researchRuntime,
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
}: Omit<ResearchPageProps, "researchRuntime"> & { researchRuntime: GlobalResearchRuntime }) {
  const t = useT();
  const language = useUiLanguage();
  const [importOpen, setImportOpen] = useState(false);
  const [forceSyncConfirmOpen, setForceSyncConfirmOpen] = useState(false);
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
    researchRuntime,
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
  const isRunning = ctrl.startingRun || ctrl.runStatus?.status === "running";

  return (
    <div className="research-studio" data-testid="research-page">
      <div className="research-studio__main" ref={mainRef} tabIndex={-1}>
        <ResearchStatusBanners
          isRunning={isRunning}
          runStatus={ctrl.runStatus}
          runPollError={ctrl.runPollError}
          cancellingRun={ctrl.cancellingRun}
          onCancelRun={() => void ctrl.handleCancelRun()}
          scanningBreadth={ctrl.scanningBreadth}
          fillingDaily={ctrl.fillingDaily}
          syncJob={ctrl.syncJob}
          syncPollError={ctrl.syncPollError}
          syncCancelling={ctrl.syncCancelling}
          onCancelSyncJob={() => void ctrl.handleCancelSyncJob()}
        />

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
              selection={{
                focusSymbol: ctrl.focusSymbol,
                onFocusSymbolChange: ctrl.setFocusSymbol,
                watchlistSymbols,
                marketRuntimeAlert,
              }}
              data={{
                cockpit: ctrl.cockpit,
                loading: ctrl.cockpitLoading,
                analogPreset: ctrl.analogPreset,
                onAnalogPresetChange: ctrl.setAnalogPreset,
                lookbackDays: ctrl.lookbackDays,
                onLookbackDaysChange: ctrl.setLookbackDays,
                webEnabled: ctrl.webEnabled,
                onWebEnabledChange: ctrl.setWebEnabled,
                warmup: {
                  marketLiveReady,
                  showGlobalColdStrip: showColdWarmupStrip,
                  coldSymbols,
                  jobRunning: marketDataJobRunning,
                  startingQuickWarmup,
                  onQuickWarmup,
                  onDismissGlobal: onDismissWarmup,
                  onOpenMarketData,
                },
              }}
              sync={{
                syncJob: ctrl.syncJob,
                syncCancelling: ctrl.syncCancelling,
                syncPollError: ctrl.syncPollError,
                syncingMacro: ctrl.syncingMacro,
                fillingDaily: ctrl.fillingDaily,
                scanningBreadth: ctrl.scanningBreadth,
                onSyncMacro: (force = false) => void ctrl.handleSyncMacro(force),
                onRequestForceSyncMacro: () => setForceSyncConfirmOpen(true),
                onFillDailyHistory: () => void ctrl.handleFillDailyHistory(),
                onScanBreadth: () => void ctrl.handleScanBreadth(),
                onCancelSyncJob: () => void ctrl.handleCancelSyncJob(),
              }}
              run={{
                isRunning,
                onStartRun: (lens, question) => void ctrl.handleStartRun(lens, question),
                onCopyExternalBundle: () => void ctrl.handleCopyExternalBundle(),
                onOpenImportModal: () => setImportOpen(true),
                onAddAndInspectSymbol,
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
        open={forceSyncConfirmOpen}
        title={t("强制全量重拉外部源")}
        description={t(
          "将忽略 12 小时缓存新鲜度与冷却状态，重新拉取 FRED、Yahoo Finance 与 Deribit 全部序列，通常耗时约 1–2 分钟并消耗代理流量。",
        )}
        confirmLabel={t("开始全量重拉")}
        onClose={() => setForceSyncConfirmOpen(false)}
        onConfirm={() => {
          setForceSyncConfirmOpen(false);
          void ctrl.handleSyncMacro(true);
        }}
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
