import { lazy, Suspense, useCallback, useMemo, useRef, useState } from "react";

import { ErrorBoundary } from "./error-boundary";
import type { MessageFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { MarketEgressSnapshot } from "@/ui/lib/market-diagnostics";
import { resolveMarketSourceState, type MarketLiveStatus } from "@/ui/lib/market-source-state";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { WorkspaceNoSymbol, WorkspacePage } from "@/ui/pages/workspace";
import type { ResearchDocumentSummaryItem, StrategicAnchorCard } from "@/ui/pages/research/research-types";
import type { ResearchSidebarSyncPayload } from "@/ui/pages/research/use-research-controller";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import type { SymbolReadinessSeed } from "@/ui/pages/workspace/symbol-readiness";
import { AppSidebar } from "./app-sidebar";
import { DesktopWindowBar } from "./desktop-window-bar";
import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import type { AppMode } from "./app-mode";
import { useGlobalMarketData } from "./use-global-market-data";

const LazySettingsPage = lazy(async () => {
  const mod = await import("@/ui/pages/settings");
  return { default: mod.SettingsPage };
});

const LazyMarketDataModal = lazy(async () => {
  const mod = await import("@/ui/pages/settings/MarketDataModal");
  return { default: mod.MarketDataModal };
});

const LazyResearchPage = lazy(async () => {
  const mod = await import("@/ui/pages/research");
  return { default: mod.ResearchPage };
});

const LazyReportPageView = lazy(async () => {
  const mod = await import("@/ui/pages/workspace/ReportPageView");
  return { default: mod.ReportPageView };
});

type AppShellViewProps = {
  appShellClassName: string;
  desktopShell?: boolean;
  activeSettingsSection: SettingsSectionId;
  filteredSymbols: MarketSymbolsResponseItem[];
  gatewayConnected: boolean | null;
  /** 失败原因（可选）：`auth` 会让侧栏显示"鉴权失败"而不是笼统的离线。 */
  gatewayFailureReason?: "auth" | "unreachable" | null;
  isAdding: boolean;
  /** 排序写回在飞：拖动与键盘移动都暂停，避免两次整表替换互相覆盖。 */
  isReordering?: boolean;
  mode: AppMode;
  /** 整页报告视图正在看的那一份（`mode === "report"` 时才有值）；null = 没有打开的报告。 */
  openReportId?: string | null;
  /** 打开一份报告（列表行、画布「查看来源报告」、页内引用跳转都走这一步）。 */
  onOpenReport?: (reportId: string) => void;
  /** 从报告页回到工作台。缺省就是切回工作台——外壳自己**能兑现**这个动作，所以它不欠谁一个空实现。 */
  onCloseReport?: () => void;
  /** 设置页上报「有无未保存的更改」；外壳据此在切走时拦截确认（见 `useSettingsLeaveGuard`）。 */
  onSettingsUnsavedChange?: (dirty: boolean) => void;
  /** 设置页写请求在飞时上报；离开守卫据此拦截切换并禁用丢弃确认。 */
  onSettingsMutatingChange?: (mutating: boolean) => void;
  onAddSymbol: () => void;
  /** 拖动/键盘调整自选顺序（完整新顺序）。缺省时列表不提供排序入口。 */
  onReorderSymbols?: (symbols: string[]) => void;
  /** 点候选即添加：候选本身来自网关目录，是完整代码。 */
  onAddCandidate?: (symbol: string) => void | boolean | Promise<void | boolean>;
  /** 输入片段的目录候选（`doge` → `DOGEUSDT`）；已加进自选的会标注出来。 */
  symbolCandidates?: Array<{ symbol: string; inWatchlist: boolean }>;
  /** 这一次问目录**没读到**答案：浮层不许空着让人以为"目录里没有这个代码"。 */
  symbolCandidatesUnavailable?: boolean;
  /** 正在检索目录（防抖 + 请求期间）：说出"正在找"，别让浮层空着。 */
  searchingSymbols?: boolean;
  onRemoveSymbol: (symbol: string) => void;
  onRetryGatewayConnection: () => void | Promise<void>;
  onSearchQueryChange: (value: string) => void;
  onSelectSymbol: (symbol: string) => void;
  providerRuntimeLabel: string;
  removingSymbols: Set<string>;
  /** 「重试连接」在飞：页面级与工作台两处卡都读它，按钮同步进入"正在重试"。 */
  retryInFlight: boolean;
  runtimeAlert: string | null;
  /** 告警属于哪条诊断检查；工作台状态条展示市场诊断时侧栏让位。 */
  runtimeAlertKind?: string | null;
  searchQuery: string;
  selectedSymbolId: string;
  /** 选中交易对的自选快照：面板第一帧的就绪种子。 */
  selectedSymbolSeed?: SymbolReadinessSeed | null;
  setActiveSettingsSection: (section: SettingsSectionId) => void;
  setMode: (mode: AppMode) => void;
  setProviderRuntimeLabel: (label: string) => void;
  marketSourceUnavailable: boolean | null;
  /** 这一轮诊断没答上来（与"还没问"分开，见 `market-source-state.ts`）。 */
  marketSourceDiagnosticsFailed?: boolean;
  /** 诊断里 `market_live` 那条检查的原文，作为离线卡上的原因展示。 */
  marketSourceUnavailableDetail?: string | null;
  /** `market_live` 的完整结论：中栏/左栏的严格 live 门与 cached 档都读它。 */
  marketSourceLiveStatus?: MarketLiveStatus;
  /** 网关实测的系统代理出口快照（直连 vs 系统代理）。 */
  marketSourceEgress?: MarketEgressSnapshot | null;
  watchlistFeedback: MessageFact | null;
  /** `true` = 这一轮还没读到自选列表（不是"读到了、是空的"）。 */
  watchlistPending?: boolean;
  /** 自选里已读到的条数：无交易对时区分“自选为空”与“有项但未选”。 */
  watchlistCount?: number;
  /** 未经搜索过滤的完整自选交易对列表，供全局行情库监控与一键预热使用。 */
  watchlistSymbols?: readonly string[];
};

const EMPTY_WATCHLIST_SYMBOLS: readonly string[] = [];
const EMPTY_SYMBOL_CANDIDATES: Array<{ symbol: string; inWatchlist: boolean }> = [];
const NOOP_OPEN_REPORT = () => undefined;
const NOOP_ADD_CANDIDATE = () => undefined;

export function AppShellView(props: AppShellViewProps) {
  const {
    appShellClassName,
    desktopShell = false,
    activeSettingsSection,
    filteredSymbols,
    gatewayConnected,
    gatewayFailureReason = null,
    isAdding,
    isReordering = false,
    mode,
    openReportId = null,
    onOpenReport = NOOP_OPEN_REPORT,
    onCloseReport,
    onSettingsUnsavedChange,
    onSettingsMutatingChange,
    onAddSymbol: handleAddSymbol,
    onReorderSymbols,
    onAddCandidate = NOOP_ADD_CANDIDATE,
    symbolCandidates = EMPTY_SYMBOL_CANDIDATES,
    symbolCandidatesUnavailable = false,
    searchingSymbols = false,
    onRemoveSymbol: handleRemoveSymbol,
    onRetryGatewayConnection: handleRetryGatewayConnection,
    onSearchQueryChange,
    onSelectSymbol: handleSelectSymbol,
    providerRuntimeLabel,
    removingSymbols,
    retryInFlight,
    runtimeAlert,
    runtimeAlertKind = null,
    searchQuery,
    selectedSymbolId,
    selectedSymbolSeed = null,
    setActiveSettingsSection,
    setMode,
    setProviderRuntimeLabel,
    marketSourceUnavailable,
    marketSourceUnavailableDetail = null,
    marketSourceLiveStatus,
    marketSourceEgress = null,
    marketSourceDiagnosticsFailed = false,
    watchlistFeedback,
    watchlistPending = false,
    watchlistCount = 0,
    watchlistSymbols,
  } = props;
  const t = useT();
  const notify = useOptionalNotify();
  const workspaceActive = mode === "workspace";
  const allWatchlistSymbols = watchlistSymbols ?? EMPTY_WATCHLIST_SYMBOLS;
  const globalMarketData = useGlobalMarketData({
    gatewayConnected,
    marketLiveReady: marketSourceLiveStatus === "ok",
    watchlistSymbols: allWatchlistSymbols,
    selectedSymbolId,
  });
  const { openModal: openGlobalMarketDataModal, startQuickWarmup } = globalMarketData;
  const [marketDataModalMounted, setMarketDataModalMounted] = useState(false);
  const openGlobalMarketData = useCallback(
    (options?: Parameters<typeof openGlobalMarketDataModal>[0]) => {
      setMarketDataModalMounted(true);
      openGlobalMarketDataModal(options);
    },
    [openGlobalMarketDataModal],
  );
  const handleOpenGlobalMarketData = useCallback(() => {
    openGlobalMarketData();
  }, [openGlobalMarketData]);
  const handleQuickWarmupSidebar = useCallback(() => {
    void startQuickWarmup();
  }, [startQuickWarmup]);
  const handleQuickWarmupResearch = useCallback(
    (symbols?: readonly string[]) => {
      void startQuickWarmup(symbols);
    },
    [startQuickWarmup],
  );
  // Chat：报告页「在会话中提问」的预置引用。状态在外壳（报告页与工作台
  // 是它的两个子层），工作台消费后清空。
  const [chatReferenceRequest, setChatReferenceRequest] = useState<string | null>(null);
  const [researchDocuments, setResearchDocuments] = useState<ResearchDocumentSummaryItem[]>([]);
  const [selectedResearchId, setSelectedResearchId] = useState<string | null>(null);
  const [researchActiveAnchor, setResearchActiveAnchor] = useState<StrategicAnchorCard | null>(null);
  const researchDeleteRef = useRef<((researchId: string) => void) | undefined>(undefined);
  const handleChatReferenceConsumed = useCallback(() => setChatReferenceRequest(null), []);
  // 中栏空态的动作必须真的落到左栏搜索框：一个只写“去搜索”的按钮是界面在承诺它做不到的事。
  const symbolSearchRef = useRef<HTMLInputElement>(null);
  const focusSymbolSearch = useCallback(() => symbolSearchRef.current?.focus(), []);
  // 会话面板只在工作台；报告页与战略研报页「在会话中提问」先切回工作台，再让研究坞切页签。
  const handleAskInChat = useCallback(
    (reportId: string) => {
      setChatReferenceRequest(reportId);
      setMode("workspace");
    },
    [setMode],
  );
  const handleAskResearchInChat = useCallback(
    (researchId: string, symbol: string | null) => {
      const targetSym = symbol ?? (selectedSymbolId || allWatchlistSymbols[0] || filteredSymbols[0]?.symbol || null);
      if (!targetSym && searchQuery.trim()) {
        onSearchQueryChange("");
      }
      if (
        !targetSym &&
        (watchlistCount ?? 0) === 0 &&
        allWatchlistSymbols.length === 0 &&
        filteredSymbols.length === 0
      ) {
        notify?.error(t("请先在左栏添加一个自选交易对后再在会话中提问。"), { key: "research-ask-chat" });
        setMode("workspace");
        window.requestAnimationFrame(() => symbolSearchRef.current?.focus());
        return;
      }
      if (targetSym && targetSym !== selectedSymbolId) handleSelectSymbol(targetSym);
      setChatReferenceRequest(researchId);
      setMode("workspace");
    },
    [
      allWatchlistSymbols,
      filteredSymbols,
      handleSelectSymbol,
      notify,
      onSearchQueryChange,
      searchQuery,
      selectedSymbolId,
      setMode,
      t,
      watchlistCount,
    ],
  );
  const handleResearchSidebarSync = useCallback((payload: ResearchSidebarSyncPayload) => {
    setResearchDocuments(payload.documents);
    setSelectedResearchId(payload.activeDocId);
    setResearchActiveAnchor(payload.activeAnchor);
    researchDeleteRef.current = payload.onDeleteDocument;
  }, []);
  const handleDeleteResearchDocument = useCallback((researchId: string) => {
    researchDeleteRef.current?.(researchId);
  }, []);
  const handleNewResearch = useCallback(() => setSelectedResearchId(null), []);
  const researchSidebar = useMemo(
    () => ({
      documents: researchDocuments,
      activeDocId: selectedResearchId,
      activeAnchor: researchActiveAnchor,
      onNewResearch: handleNewResearch,
      onSelectDocument: setSelectedResearchId,
      onDeleteDocument: handleDeleteResearchDocument,
    }),
    [handleDeleteResearchDocument, handleNewResearch, researchActiveAnchor, researchDocuments, selectedResearchId],
  );
  const researchWatchlistSymbols = useMemo(
    () => (allWatchlistSymbols.length > 0 ? [...allWatchlistSymbols] : filteredSymbols.map((item) => item.symbol)),
    [allWatchlistSymbols, filteredSymbols],
  );
  const handleAddAndInspectSymbol = useCallback(
    (sym: string) => {
      void Promise.resolve(onAddCandidate(sym)).then((added) => {
        if (added === false) return;
        handleSelectSymbol(sym);
        setMode("workspace");
      });
    },
    [handleSelectSymbol, onAddCandidate, setMode],
  );
  const handleInspectResearchSymbol = useCallback(
    (sym: string) => {
      handleSelectSymbol(sym);
      setMode("workspace");
    },
    [handleSelectSymbol, setMode],
  );
  // 换标的动效只落在**信息变化的最小承载者**上：K 图由图表区自己淡入、自选由选中卡名称
  // 播 label-in。页层（工具条 / 右栏 / 画布容器）不重放整层入场——那一层里大部分
  // 内容在换标的时并没有变，整层淡出/模糊会把没变的东西一起拖进闪烁。页层的 CSS 入场仍只
  // 服务工作台 ↔ 设置 ↔ 报告页的切换。

  // 这两个页层是 memo 的：报价 tick 只该更新侧栏价格，不该重排设置表单与报告正文。
  const handleRuntimeSync = useCallback(
    (label: string) => {
      setProviderRuntimeLabel(label);
    },
    [setProviderRuntimeLabel],
  );
  const closeReportPage = useCallback(() => setMode("workspace"), [setMode]);

  // 主内容区那格（没有选中标的时）读的是**同一个值**画布读的那个：行情源怎么了只算一处，
  // 各出口只决定"这一面说不说、以什么形态说"。自选列表自身的加载/空态归左栏说；
  // 中栏只负责行情源结论与"工作台现在能做什么"，避免同一事实两处播报。
  const marketSource = resolveMarketSourceState({
    // 与传给 WorkspacePage 的 gatewayFailure 同一句表达式：`false` 才是结论，`null` 只是还没问。
    gatewayDown: gatewayConnected === false ? (gatewayFailureReason ?? "unreachable") : null,
    marketUnavailable: marketSourceUnavailable,
    marketUnavailableDetail: marketSourceUnavailableDetail,
    marketLiveStatus: marketSourceLiveStatus,
    marketEgress: marketSourceEgress,
    diagnosticsFailed: marketSourceDiagnosticsFailed,
  });
  // 左栏价格与中栏同一道门：只有 `market_live=ok` 才显示。`undefined` 是测试/嵌套装配
  // 不参与这道门时的旧行为（生产 App 总会传入 null 或真实状态）。
  const showQuotes =
    marketSourceLiveStatus === undefined ? marketSource.kind === "ok" : marketSourceLiveStatus === "ok";

  return (
    <ErrorBoundary>
      <div className={appShellClassName}>
        {desktopShell ? <DesktopWindowBar /> : null}
        <a href="#main-content" className="skip-link">
          {t("跳到主内容")}
        </a>
        <AppSidebar
          mode={mode}
          activeSettingsSection={activeSettingsSection}
          filteredSymbols={filteredSymbols}
          gatewayConnected={gatewayConnected}
          gatewayFailureReason={gatewayFailureReason}
          isAdding={isAdding}
          isReordering={isReordering}
          showQuotes={showQuotes}
          onAddSymbol={handleAddSymbol}
          onReorderSymbols={onReorderSymbols}
          onAddCandidate={onAddCandidate}
          symbolCandidates={symbolCandidates}
          symbolCandidatesUnavailable={symbolCandidatesUnavailable}
          searchingSymbols={searchingSymbols}
          onRemoveSymbol={handleRemoveSymbol}
          onSearchQueryChange={onSearchQueryChange}
          onSelectSymbol={handleSelectSymbol}
          providerRuntimeLabel={providerRuntimeLabel}
          removingSymbols={removingSymbols}
          runtimeAlert={runtimeAlert}
          runtimeAlertKind={runtimeAlertKind}
          searchInputRef={symbolSearchRef}
          searchQuery={searchQuery}
          selectedSymbolId={selectedSymbolId}
          setActiveSettingsSection={setActiveSettingsSection}
          setMode={setMode}
          watchlistFeedback={watchlistFeedback}
          watchlistPending={watchlistPending}
          researchSidebar={researchSidebar}
          marketDataStatus={globalMarketData.sidebarStatus}
          showWarmupCard={globalMarketData.showOnboardingStrip}
          startingQuickWarmup={globalMarketData.startingQuickWarmup}
          onQuickWarmup={handleQuickWarmupSidebar}
          onDismissWarmup={globalMarketData.dismissOnboarding}
          onOpenMarketData={handleOpenGlobalMarketData}
        />

        <main id="main-content" className="workspace">
          <div className="workspace-page-stack">
            {selectedSymbolId || mode === "workspace" ? (
              <div
                className={`workspace-page-layer workspace-page-layer--workbench${workspaceActive ? " is-active" : ""}`}
                aria-hidden={!workspaceActive}
              >
                <ErrorBoundary compact resetKey={`${mode}:${selectedSymbolId}`}>
                  {selectedSymbolId ? (
                    <WorkspacePage
                      selectedSymbolId={selectedSymbolId}
                      symbolSeed={selectedSymbolSeed}
                      isActive={workspaceActive}
                      openReportId={openReportId}
                      onOpenReport={onOpenReport}
                      chatPendingReference={chatReferenceRequest}
                      onChatPendingReferenceConsumed={handleChatReferenceConsumed}
                      gatewayFailure={gatewayConnected === false ? (gatewayFailureReason ?? "unreachable") : null}
                      marketUnavailable={marketSourceUnavailable}
                      marketUnavailableDetail={marketSourceUnavailableDetail}
                      marketLiveStatus={marketSourceLiveStatus}
                      marketEgress={marketSourceEgress}
                      diagnosticsFailed={marketSourceDiagnosticsFailed}
                      onRetryGatewayConnection={handleRetryGatewayConnection}
                      retryInFlight={retryInFlight}
                      onFocusSymbolSearch={focusSymbolSearch}
                      onOpenMarketData={openGlobalMarketData}
                    />
                  ) : (
                    <WorkspaceNoSymbol
                      marketSource={marketSource}
                      watchlistPending={watchlistPending}
                      watchlistCount={watchlistCount}
                      onRetryGatewayConnection={handleRetryGatewayConnection}
                      retryInFlight={retryInFlight}
                      onFocusSymbolSearch={focusSymbolSearch}
                    />
                  )}
                </ErrorBoundary>
              </div>
            ) : null}
            {mode === "research" ? (
              <div className="workspace-page-layer is-active research-page-layer">
                <ErrorBoundary compact resetKey="research">
                  <Suspense fallback={null}>
                    <LazyResearchPage
                      watchlistSymbols={researchWatchlistSymbols}
                      selectedResearchId={selectedResearchId}
                      marketRuntimeAlert={runtimeAlert}
                      marketLiveReady={marketSourceLiveStatus === "ok"}
                      marketDataVersion={globalMarketData.marketDataVersion}
                      showColdWarmupStrip={globalMarketData.showOnboardingStrip}
                      coldSymbols={globalMarketData.readiness.coldSymbols}
                      marketDataJobRunning={globalMarketData.readiness.jobRunning}
                      startingQuickWarmup={globalMarketData.startingQuickWarmup}
                      onQuickWarmup={handleQuickWarmupResearch}
                      onDismissWarmup={globalMarketData.dismissOnboarding}
                      onOpenMarketData={openGlobalMarketData}
                      onSidebarSync={handleResearchSidebarSync}
                      onAddAndInspectSymbol={handleAddAndInspectSymbol}
                      onInspectSymbol={handleInspectResearchSymbol}
                      onAskInChat={handleAskResearchInChat}
                    />
                  </Suspense>
                </ErrorBoundary>
              </div>
            ) : null}
            {mode === "settings" ? (
              <div className="workspace-page-layer is-active settings-page-layer">
                <ErrorBoundary compact resetKey={`settings:${activeSettingsSection}`}>
                  <Suspense fallback={null}>
                    <LazySettingsPage
                      activeSection={activeSettingsSection}
                      onRuntimeSync={handleRuntimeSync}
                      onUnsavedChange={onSettingsUnsavedChange}
                      onMutatingChange={onSettingsMutatingChange}
                      onNavigateMode={setMode}
                      onSelectSection={setActiveSettingsSection}
                      onOpenMarketData={handleOpenGlobalMarketData}
                    />
                  </Suspense>
                </ErrorBoundary>
              </div>
            ) : null}
            {/* 报告整页：与设置页同一套页面层机制。工作台层被 `workspaceActive` 摘掉
                `is-active`（display 切换、**不卸载**），所以返回时选中的交易对与图表都还在。 */}
            {mode === "report" && openReportId && selectedSymbolId ? (
              // `report-page-layer` 只干一件事：把这一层刷成白的。设置页自己画白、
              // 空态层靠 `page-shell` 画白，报告层两样都没有，不刷就透出"桌面灰"。
              // 不能写在裸 `.workspace-page-layer` 上——工作台层共用那个类，会连画布的灰底一起刷白。
              <div className="workspace-page-layer is-active report-page-layer">
                <ErrorBoundary compact resetKey={`report:${selectedSymbolId}:${openReportId}`}>
                  <Suspense fallback={null}>
                    <LazyReportPageView
                      onBack={onCloseReport ?? closeReportPage}
                      onOpenReport={onOpenReport}
                      onAskInChat={handleAskInChat}
                      reportId={openReportId}
                      symbol={selectedSymbolId}
                    />
                  </Suspense>
                </ErrorBoundary>
              </div>
            ) : null}
          </div>
        </main>
        {marketDataModalMounted || globalMarketData.modalOpen ? (
          <Suspense fallback={null}>
            <LazyMarketDataModal
              open={globalMarketData.modalOpen}
              onOpenChange={globalMarketData.setModalOpen}
              focusSymbol={globalMarketData.modalFocusSymbol}
              initialScope={globalMarketData.modalInitialScope}
              onJobChange={globalMarketData.handleModalJobChange}
              onCoverageChange={globalMarketData.handleModalCoverageChange}
            />
          </Suspense>
        ) : null}
      </div>
    </ErrorBoundary>
  );
}
