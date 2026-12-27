import { lazy, memo, Suspense, useCallback, useEffect, useRef, useState } from "react";

import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { Search } from "lucide-react";

import { ReportRailContent } from "./RailContent";
import { ReportPlanProjectionCard } from "./ReportPlanProjectionCard";
import { ResearchDockFrame, ResearchPanel } from "./research-dock-frame";
import { ResearchEmptyState } from "./research-empty-state";
import { WorkspaceRecognitionPanel } from "./recognition/WorkspaceRecognitionPanel";
import type { WorkspaceRecognitionGroup } from "./recognition/use-workspace-recognition";
import { WorkspaceAnalysisWorkbench, type WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { DEFAULT_RESEARCH_TAB, type ResearchTab } from "./workspace-controller-types";

const LazyChatPanel = lazy(async () => {
  const mod = await import("./chat/ChatPanel");
  return { default: mod.ChatPanel };
});

interface WorkspaceResearchDockReportsProps {
  report: ReportRecordResponse | null;
  reports: ReportRecordResponse[];
  selectedReportId: string;
  onSelectReport: (reportId: string) => void;
  isReportPreviewEnabled?: boolean;
  onToggleReportPreview?: () => void;
  onOpenReport?: (reportId: string) => void;
  onDeleteReport?: (reportId: string) => Promise<string | null>;
  reportDetailError?: ErrorFact | null;
  isLoadingReportDetail?: boolean;
  onRetryReportDetail?: () => void;
  reportsError?: ErrorFact | null;
  onRetryReports?: () => void;
  isLoadingReports?: boolean;
  reportsTotal?: number;
  hasMoreReports?: boolean;
  isLoadingMoreReports?: boolean;
  onLoadMoreReports?: () => void;
  loadMoreReportsError?: ErrorFact | null;
}

interface WorkspaceResearchDockChatProps {
  availableModels?: string[];
  visionModels?: string[];
  defaultModel?: string;
  settingsLoadFailed?: boolean;
  onRetrySettings?: () => void;
  pendingReference?: string | null;
  onPendingReferenceConsumed?: () => void;
}

interface WorkspaceResearchDockShellProps {
  activeTab?: ResearchTab;
  onActiveTabChange?: (tab: ResearchTab) => void;
  isActive?: boolean;
  onWidthTransitionEnd?: () => void;
  chartTimeframe?: string;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}

export interface WorkspaceResearchDockProps {
  analysis: WorkspaceAnalysisWorkbenchProps;
  recognition?: WorkspaceRecognitionGroup | null;
  reports: WorkspaceResearchDockReportsProps;
  chat: WorkspaceResearchDockChatProps;
  shell: WorkspaceResearchDockShellProps;
}

function WorkspaceResearchDockComponent({
  analysis: analysisProps,
  recognition = null,
  reports: reportsGroup,
  chat: chatGroup,
  shell,
}: WorkspaceResearchDockProps) {
  const {
    report,
    reports,
    selectedReportId,
    onSelectReport,
    isReportPreviewEnabled = true,
    onToggleReportPreview,
    onOpenReport,
    onDeleteReport,
    reportDetailError,
    isLoadingReportDetail,
    onRetryReportDetail,
    reportsError,
    onRetryReports,
    isLoadingReports,
    reportsTotal,
    hasMoreReports,
    isLoadingMoreReports,
    onLoadMoreReports,
    loadMoreReportsError,
  } = reportsGroup;
  const {
    availableModels: chatAvailableModels = [],
    visionModels: chatVisionModels = [],
    defaultModel: chatDefaultModel = "",
    settingsLoadFailed: chatSettingsLoadFailed = false,
    onRetrySettings: onRetryChatSettings,
    pendingReference: chatPendingReference = null,
    onPendingReferenceConsumed: onChatPendingReferenceConsumed,
  } = chatGroup;
  const {
    activeTab: controlledTab,
    onActiveTabChange,
    isActive = true,
    onWidthTransitionEnd,
    chartTimeframe,
    onOpenMarketData,
  } = shell;
  const t = useT();
  const [uncontrolledTab, setUncontrolledTab] = useState<ResearchTab>(DEFAULT_RESEARCH_TAB);
  const [chatMounted, setChatMounted] = useState(false);
  const [recognitionMounted, setRecognitionMounted] = useState(false);
  const [pendingWorkspacePrompt, setPendingWorkspacePrompt] = useState<string | null>(null);
  const activeTab = controlledTab ?? uncontrolledTab;
  const shouldRenderChat = chatMounted || activeTab === "chat";
  const shouldRenderRecognition = recognitionMounted || activeTab === "recognition";
  const tabRefs = useRef<Partial<Record<ResearchTab, HTMLButtonElement | null>>>({});
  const dockRef = useRef<HTMLElement | null>(null);
  const lastNonChatTabRef = useRef<ResearchTab>(DEFAULT_RESEARCH_TAB);

  useEffect(() => {
    if (activeTab === "chat") setChatMounted(true);
    if (activeTab === "recognition") setRecognitionMounted(true);
  }, [activeTab]);

  useEffect(() => {
    if (activeTab !== "chat") lastNonChatTabRef.current = activeTab;
  }, [activeTab]);

  const selectTab = useCallback(
    (tab: ResearchTab, shouldFocus = false) => {
      if (controlledTab === undefined) setUncontrolledTab(tab);
      onActiveTabChange?.(tab);
      if (shouldFocus) tabRefs.current[tab]?.focus();
    },
    [controlledTab, onActiveTabChange],
  );

  const closeChat = useCallback(() => {
    selectTab(lastNonChatTabRef.current, true);
  }, [selectTab]);

  const handleAskInChat = useCallback(
    (prompt: string) => {
      setPendingWorkspacePrompt(prompt);
      selectTab("chat", true);
    },
    [selectTab],
  );

  const handleWorkspacePromptConsumed = useCallback(() => {
    setPendingWorkspacePrompt(null);
  }, []);

  useEffect(() => {
    if (chatPendingReference !== null) selectTab("chat", true);
  }, [chatPendingReference, selectTab]);

  const selectedItem = report ? reports.find((item) => item.report_id === report.report_id) : undefined;
  const referencedId = selectedItem?.reference_report_id ?? report?.reference?.report_id ?? null;
  const referencedReport = referencedId ? reports.find((candidate) => candidate.report_id === referencedId) : undefined;
  const projectionSourceNote = referencedId
    ? t("引自 {source}", {
        source: referencedReport ? formatTimestampOrDash(referencedReport.updated_at) : t("更早的一份"),
      })
    : null;

  return (
    <ResearchDockFrame
      activeTab={activeTab}
      onTabChange={selectTab}
      dockRef={dockRef}
      tabRefs={tabRefs}
      onWidthTransitionEnd={onWidthTransitionEnd}
    >
      <ResearchPanel active={activeTab === "chat"} id="chat">
        {shouldRenderChat ? (
          <Suspense fallback={null}>
            <LazyChatPanel
              availableModels={chatAvailableModels}
              visionModels={chatVisionModels}
              defaultModel={chatDefaultModel}
              settingsLoadFailed={chatSettingsLoadFailed}
              onRetrySettings={onRetryChatSettings}
              isVisible={activeTab === "chat" && isActive}
              pendingReferenceFromReport={chatPendingReference}
              pendingPromptFromWorkspace={pendingWorkspacePrompt}
              workspaceSymbol={analysisProps.task.symbol}
              workspaceTimeframe={chartTimeframe}
              onClose={closeChat}
              onPendingReferenceConsumed={onChatPendingReferenceConsumed ?? (() => undefined)}
              onPendingPromptConsumed={handleWorkspacePromptConsumed}
            />
          </Suspense>
        ) : (
          <p className="sr-only">{t("会话在右侧面板中打开。")}</p>
        )}
      </ResearchPanel>
      <ResearchPanel active={activeTab === "analysis"} id="analysis">
        <WorkspaceAnalysisWorkbench {...analysisProps} />
      </ResearchPanel>
      <ResearchPanel
        active={activeTab === "recognition"}
        className={shouldRenderRecognition && !recognition ? "workspace-research-dock__panel--empty" : undefined}
        id="recognition"
      >
        {!shouldRenderRecognition ? null : recognition ? (
          <WorkspaceRecognitionPanel
            symbol={analysisProps.task.symbol}
            timeframe={chartTimeframe ?? analysisProps.analysis.analysisTimeframe}
            recognition={recognition}
            onAskInChat={handleAskInChat}
            onOpenMarketData={onOpenMarketData}
          />
        ) : (
          <ResearchEmptyState
            icon={<Search size={20} strokeWidth={1.8} />}
            title={t("暂无本地 K 线样本")}
            detail={t("待当前交易对的已收盘 K 线载入本地后，自动执行结构扫描。")}
            action={
              onOpenMarketData ? (
                <Button
                  size="dense"
                  variant="quiet"
                  onClick={() => onOpenMarketData({ focusSymbol: analysisProps.task.symbol, scope: "focus" })}
                >
                  {t("下载 {symbol} 历史", { symbol: analysisProps.task.symbol })}
                </Button>
              ) : null
            }
          />
        )}
      </ResearchPanel>
      <ResearchPanel
        active={activeTab === "report"}
        className={reports.length === 0 ? "workspace-research-dock__panel--report-empty" : undefined}
        id="report"
      >
        {onToggleReportPreview ? (
          <ReportPlanProjectionCard
            report={report}
            hasReports={reports.length > 0}
            isLoadingReportDetail={isLoadingReportDetail}
            previewEnabled={isReportPreviewEnabled}
            onTogglePreview={onToggleReportPreview}
            sourceNote={projectionSourceNote}
            sourceReportId={referencedId}
            onOpenReport={onOpenReport}
          />
        ) : null}
        <ReportRailContent
          reports={reports}
          selectedReportId={selectedReportId}
          onSelectReport={onSelectReport}
          onDeleteReport={onDeleteReport}
          detailError={reportDetailError}
          isLoadingDetail={isLoadingReportDetail}
          onRetryDetail={onRetryReportDetail}
          reportsError={reportsError}
          onRetryReports={onRetryReports}
          isLoadingReports={isLoadingReports}
          reportsTotal={reportsTotal}
          hasMoreReports={hasMoreReports}
          isLoadingMoreReports={isLoadingMoreReports}
          onLoadMoreReports={onLoadMoreReports}
          loadMoreReportsError={loadMoreReportsError}
          onOpenReport={onOpenReport}
        />
      </ResearchPanel>
    </ResearchDockFrame>
  );
}

export const WorkspaceResearchDock = memo(WorkspaceResearchDockComponent);
