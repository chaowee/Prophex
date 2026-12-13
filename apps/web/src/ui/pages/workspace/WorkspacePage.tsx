import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { ChartPanel } from "@/ui/patterns/chart-panel";
import type { ChartIndicatorInstance } from "@/ui/patterns/chart-panel";
import {
  useIndicatorPreference,
  writeIndicatorPreference,
  dedupeIndicatorInstances,
} from "@/ui/patterns/chart-panel/chart-panel-runtime";
import type { MarketEgressSnapshot } from "@/ui/lib/market-diagnostics";
import { resolveMarketSourceState, type MarketLiveStatus } from "@/ui/lib/market-source-state";

import { useWorkspaceRecognition } from "./recognition/use-workspace-recognition";
import { useWorkspaceController } from "./useWorkspaceController";
import { buildWorkspaceOfflineCard } from "./workspace-offline-card";
import { WorkspaceLazyModals } from "./WorkspaceLazyModals";
import { useSymbolReadiness } from "./use-symbol-readiness";
import type { SymbolReadinessSeed } from "./symbol-readiness";
import { formatMarketStatusMessage } from "./workspace-labels";
import { computeWarmupBars, resolveMarketAvailability } from "./workspace-controller-utils";
import {
  resolveChartFreshnessTimestamp,
  resolveChartStatusLabel,
  resolveMarketFreshnessDisplay,
} from "./market-freshness";
import { resolveWorkspaceNotice } from "./workspace-notice";
import type { WorkspaceGatewayFailure } from "./workspace-controller-types";
import { analysisPanelProps } from "./workspace-analysis-props";
import { WorkspaceMarketToolbar } from "./WorkspaceMarketToolbar";
import { WorkspaceOfflineCenter } from "./WorkspaceOfflineCenter";
import { WorkspaceResearchDock } from "./WorkspaceResearchDock";
import { resolveCanvasSurface } from "./workspace-canvas-surface";

interface WorkspacePageProps {
  selectedSymbolId: string;
  /** 选中交易对的自选快照：面板第一帧的就绪种子；缺省 null 时按未知处理。 */
  symbolSeed?: SymbolReadinessSeed | null;
  isActive?: boolean;
  /** 网关失败的原因：`auth` = 本地 token 不被接受，`unreachable` = 够不着；`null` = 这一轮没有失败结论。 */
  gatewayFailure?: WorkspaceGatewayFailure;
  /** 行情源不可用；null 或未传 = 本轮没有诊断结论，此时不断言不可用。 */
  marketUnavailable?: boolean | null;
  /** 诊断里 market_live 那条检查的原因（已由控制器翻成中文，如「行情探测请求超时」），只作为原因展示。 */
  marketUnavailableDetail?: string | null;
  /** `market_live` 的完整结论：中栏的严格 live 门读它。`undefined` = 调用方不参与这道门（测试/嵌套装配）。 */
  marketLiveStatus?: MarketLiveStatus;
  /** 网关实测的系统代理出口快照（直连 vs 系统代理）。 */
  marketEgress?: MarketEgressSnapshot | null;
  /** 这一轮诊断没答上来（与"还没问"分开，见 `market-source-state.ts`）。 */
  diagnosticsFailed?: boolean;
  onRetryGatewayConnection?: () => void | Promise<void>;
  /** 「重试连接」在飞：由网关控制器**一处**持有，两处卡读同一个值。 */
  retryInFlight?: boolean;
  /** 中栏动作聚焦左栏搜索框；没有这个句柄就不渲染会点空的按钮。 */
  onFocusSymbolSearch?: () => void;
  /** 打开一份报告的整页视图：列表行与画布建议两处入口都走它。
   * 缺省是空操作（测试与嵌套装配用）：报告页那一层由 App 持有，工作台这层只负责"表达意图"——
   * 点列表行仍会把该份标记为选中，所以缺省时也不是"点了没反应"。 */
  /** 整页报告视图当前正在打开的那一份（用于将“更早/更新一份”切换同步回工作台选中项）。 */
  openReportId?: string | null;
  onOpenReport?: (reportId: string) => void;
  /** Chat：报告页「在会话中提问」预置的引用 id；消费（抽屉打开并带上）后由这里清空。 */
  chatPendingReference?: string | null;
  onChatPendingReferenceConsumed?: () => void;
  /** 打开全站单一「行情数据」浮层，供识别空态与缺口浮层就地直达。 */
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}

function WorkspacePageComponent({
  selectedSymbolId,
  symbolSeed = null,
  isActive = true,
  openReportId = null,
  onOpenReport = () => undefined,
  chatPendingReference = null,
  onChatPendingReferenceConsumed = () => undefined,
  gatewayFailure = null,
  marketUnavailable = null,
  marketUnavailableDetail = null,
  marketLiveStatus,
  marketEgress = null,
  diagnosticsFailed = false,
  onRetryGatewayConnection,
  retryInFlight = false,
  onFocusSymbolSearch,
  onOpenMarketData,
}: WorkspacePageProps) {
  const t = useT();
  const uiLanguage = useUiLanguage();
  const indicatorInstances = useIndicatorPreference();
  const [isTimeframeCatalogOpen, setIsTimeframeCatalogOpen] = useState(false);
  // 「回到最新」的显式意图：每按一次递增，图表运行时据此置"停在当下"的标记并发那次取数。
  const [returnToLatestToken, setReturnToLatestToken] = useState(0);
  // 指标预热需求：market 层据此决定首次取多少根，需求变大时它自己补拉。
  const warmupBars = useMemo(() => computeWarmupBars(indicatorInstances), [indicatorInstances]);
  const [railTransitionEndToken, setRailTransitionEndToken] = useState(0);
  const [isRetryingChart, setIsRetryingChart] = useState(false);
  // 中栏一旦连上过 live 或已渲染过本地缓存即解锁：之后切标/切周期在飞期间不闪回离线卡。
  const canvasUnlockedRef = useRef(false);
  const { market, chartAssets, reports, task, analysis, ui } = useWorkspaceController({
    isActive,
    selectedSymbolId,
    warmupBars,
    indicatorInstances,
    gatewayFailure,
    marketLive: marketLiveStatus === "ok",
    marketUnavailable,
    gapSourceUnavailable: marketUnavailable === true || marketLiveStatus === "attention",
  });
  const hasChartPoints = (market.chart?.points.length ?? 0) > 0;
  const isMarketLoadingRef = useRef(market.isLoading || market.isLoadingHistory);
  isMarketLoadingRef.current = market.isLoading || market.isLoadingHistory;
  useEffect(() => {
    if (marketLiveStatus === "ok" || hasChartPoints) canvasUnlockedRef.current = true;
  }, [hasChartPoints, marketLiveStatus]);
  useEffect(() => {
    if (!market.isLoading && !market.isLoadingHistory) setIsRetryingChart(false);
  }, [market.isLoading, market.isLoadingHistory]);
  // 回调恒等引用：ChartPanel 是 memo 的，报价 tick 带来的页面重渲染不该击穿图表子树。
  const handleIndicatorsChange = useCallback((next: ChartIndicatorInstance[]) => {
    writeIndicatorPreference(dedupeIndicatorInstances(next));
  }, []);
  const handleOpenFocusedMarketData = useCallback(() => {
    onOpenMarketData?.({ focusSymbol: selectedSymbolId, scope: "focus" });
  }, [onOpenMarketData, selectedSymbolId]);
  // 同一理由（右栏列表是 memo 的）：这两枚只做转发，身份不该跟着 tick 换。
  const { selectReport, openReportFromChart } = reports;
  useEffect(() => {
    if (
      openReportId &&
      reports.reports.some(
        (item) => item.report_id === openReportId && item.symbol.toUpperCase() === selectedSymbolId.toUpperCase(),
      )
    ) {
      selectReport(openReportId);
    }
  }, [openReportId, reports.reports, selectReport, selectedSymbolId]);
  const handleSelectReport = useCallback(
    (reportId: string) => {
      selectReport(reportId);
    },
    [selectReport],
  );
  // 选中与"打开整页"是两件事：选中给画布建议定锚，打开才是进入报告页。
  const handleOpenReport = useCallback(
    (reportId: string) => {
      openReportFromChart(reportId);
      onOpenReport(reportId);
    },
    [onOpenReport, openReportFromChart],
  );

  // 故障态只有一种形态：布局不编码原因，差别由文案承担。
  const marketSource = resolveMarketSourceState({
    gatewayDown: gatewayFailure,
    marketUnavailable,
    marketUnavailableDetail,
    marketLiveStatus,
    marketEgress,
    diagnosticsFailed,
    // 只有这一层拿得到：该交易对这一次请求失败（爆炸半径是画布，不是整应用）。
    symbolError: market.marketError,
  });
  //
  // 中栏的连接门是**严格 live**：`marketLiveStatus` 不是 ok 时，即使本地库里有 cached 点也不画——
  // 中栏是实时行情的门面，缓存图会让人以为源已连通。门一旦解锁（本页生命周期内连上过 live），
  // 之后断线就回到旧判据：有图留图 + 通知，不把已画的收走。
  // `isMarketSourceDown`（只认 down）仍只服务 readiness，不与这道门混用。
  const isMarketSourceDown = marketSource.kind === "down";
  // 本地已有缓存 K 线时直接开放画布渲染；仅在无可用 K 线点且未连通 live 时由连接卡占屏。
  const canvasGateClosed =
    marketLiveStatus !== undefined && marketLiveStatus !== "ok" && !canvasUnlockedRef.current && !hasChartPoints;
  const readiness = useSymbolReadiness({
    symbol: selectedSymbolId,
    seed: symbolSeed,
    task: task.task,
    taskConfirmed: task.taskConfirmed,
    taskProbeNotice: task.taskProbeNotice,
    detailSymbol: market.detail?.symbol ?? null,
    detailDataSource: market.detail?.data_source ?? null,
    marketSourceDown: isMarketSourceDown,
  });
  const chartPoints = useMemo(() => market.chart?.points ?? [], [market.chart]);
  const closedBarKey = useMemo(() => {
    if (chartPoints.length >= 2) return chartPoints[chartPoints.length - 2]!.ts;
    return chartPoints[0]?.ts ?? "";
  }, [chartPoints]);
  const recognition = useWorkspaceRecognition({
    selectedSymbolId,
    timeframe: market.timeframe,
    closedBarKey,
    isRecognitionActive: ui.researchTab === "recognition",
    chartAssets: chartAssets.chartAssets,
    onCreateAsset: chartAssets.createChartAsset,
  });

  // "还在确认 / 问过了没答上来"这两档的**判据与措辞**都在 `market-source-state.ts`（那里把
  // "还没问"与"这一轮没拿到"分开）；这里只剩"卡片什么时候才该占屏"这一件事，见下面。

  // 没有载荷时用诊断结论兜底（见 resolveMarketAvailability）：诊断已判可用时，面板该说
  // "正在加载图表"而不是"正在确认行情源"。这也让面板里那条"未知"分支只在真的没有结论时命中。
  const marketAvailability = resolveMarketAvailability({
    chartAvailable: market.chart?.market_available,
    detailAvailable: market.detail?.market_available,
    marketUnavailable,
  });

  // 工具条常驻读数统一承担连接状态、快照降级与上游阻断摘要，画布内不再重复叠放常驻状态药丸。
  const marketFreshness = resolveMarketFreshnessDisplay(
    market.streamStatus,
    resolveChartFreshnessTimestamp(market.chart, market.detail),
    market.chart?.data_source,
    market.hasNewerBars,
    market.streamLastEventAt === null,
    market.chartStalledSeconds,
    {
      marketUnavailable,
      marketUnavailableDetail,
      marketEgress,
      symbolUnavailable: market.marketError !== null,
    },
  );

  // 画布内通知槽只保留显式取数失败与图层工作区通知，缺口归控制栏胶囊折叠展示。
  const workspaceNotice = resolveWorkspaceNotice({
    chartRefreshMessage: market.chartRefreshMessage,
    chartAssetNotice: chartAssets.chartAssetNotice,
  });

  const retryMarketConnection = async () => {
    await onRetryGatewayConnection?.();
    market.refreshMarket();
  };

  const sourceDegraded =
    marketUnavailable === true || marketLiveStatus === "attention" || market.chart?.data_source === "cached";
  const canRetryMarket = Boolean(market.chartRefreshMessage) || sourceDegraded || market.marketError !== null;
  const handleRetryMarket = () => {
    setIsRetryingChart(true);
    void (async () => {
      let triggeredRefresh = false;
      try {
        if (sourceDegraded) {
          await onRetryGatewayConnection?.();
        }
        triggeredRefresh = true;
        if (market.chartRefreshMessage) {
          market.retryChartFailure();
        } else {
          market.refreshMarket();
        }
      } finally {
        if (!triggeredRefresh && !isMarketLoadingRef.current) setIsRetryingChart(false);
      }
    })();
  };

  // 卡片只在**等待那一档**出现：还没有任何行情载荷、且请求确实在飞。判据里那个 `isLoading`
  // 不是多余的——切周期/换交易对会先置空 chart 再重取，去掉它会闪一帧故障卡（
  // "问过了没答上来"那一档由 `market-source-state` 与主区那张卡说，两者不是同一件事）。
  const hasMarketPayload = market.chart !== null || market.detail !== null;
  const canvasSurface = resolveCanvasSurface({
    marketSource,
    hasMarketPayload,
    isLoading: market.isLoading,
    hasChartPoints,
  });
  const offlineCard = buildWorkspaceOfflineCard({
    canvasGateClosed,
    canvasSurface,
    marketSource,
    retryInFlight,
    onRetry: () => void retryMarketConnection(),
  });

  const handleWidthTransitionEnd = useCallback(() => {
    setRailTransitionEndToken((token) => token + 1);
  }, []);

  const researchAnalysisProps = useMemo(
    () =>
      analysisPanelProps({
        groups: { analysis, reports, task, ui },
        selectedSymbolId,
        readiness,
        marketBlockHint: marketFreshness.analysisHint,
      }),
    [analysis, marketFreshness.analysisHint, readiness, reports, selectedSymbolId, task, ui],
  );

  return (
    <div className="workspace-layout">
      {offlineCard ? (
        <WorkspaceOfflineCenter
          statusCard={offlineCard}
          symbol={selectedSymbolId}
          timeframe={market.timeframe}
          reports={reports.reports}
          onOpenReport={handleOpenReport}
          onFocusSymbolSearch={onFocusSymbolSearch}
        />
      ) : (
        <section className="workspace-canvas" aria-label={t("主观交易画布（图表）")}>
          <>
            <WorkspaceMarketToolbar
              symbol={selectedSymbolId}
              freshness={marketFreshness.label}
              freshnessTooltip={marketFreshness.tooltip}
              freshnessAttention={marketFreshness.attention}
              freshnessPopover={marketFreshness.popover}
              price={market.detail?.market.price ?? null}
              livePriceStore={market.livePriceStore}
              timeframe={market.timeframe}
              hasNewerBars={market.hasNewerBars}
              isLoading={market.isLoading}
              canRetryMarket={canRetryMarket}
              isRetryingMarket={retryInFlight || isRetryingChart}
              streamStatus={market.streamStatus}
              onReturnToLatest={() => {
                market.prepareReturnToLatest();
                setReturnToLatestToken((token) => token + 1);
              }}
              onRetryMarket={handleRetryMarket}
              onResubscribeStream={() => market.resubscribeStream()}
              onTimeframeChange={market.setTimeframe}
              onOpenTimeframeCatalog={() => setIsTimeframeCatalogOpen(true)}
            />

            <ChartPanel
              isActive={isActive}
              railExpanded={ui.researchTab === "chat"}
              railTransitionEndToken={railTransitionEndToken}
              language={uiLanguage}
              timezone={Intl.DateTimeFormat().resolvedOptions().timeZone}
              indicatorInstances={indicatorInstances}
              symbol={selectedSymbolId}
              data={chartPoints}
              dataTimeframe={market.chart?.timeframe ?? null}
              dataSymbol={market.chart?.symbol ?? null}
              timeframe={market.timeframe}
              dataSource={market.chart?.data_source}
              // 视口在不在最右由图表运行时上报：跟随 / 浏览两态不再由加载路径推导。
              onViewportFollowingChange={market.setViewportFollowing}
              // 首次取数就失败与"该周期确实没有行情"必须分开：这条旗标只说"这次没取到"，
              // 不与后端随快照发来的状态串共用一条判据（见 `buildEmptyState`）。
              loadFailed={market.chartRefreshMessage !== null && (market.chart?.points.length ?? 0) === 0}
              // 后端偶尔回英文状态串（如 "Binance live market feed is fresh."）；
              // formatMarketStatusMessage 把已知状态映射为中文（未识别的原样返回），
              // 空态副文案拿到的总是映射后的结果。本次刷新失败的事实先组装成句子。
              statusMessage={
                market.chartRefreshMessage !== null
                  ? formatErrorFact(market.chartRefreshMessage)
                  : (formatMarketStatusMessage(market.chart?.status_message ?? null, market.chart?.status_code) ??
                    (market.marketError === null ? null : formatErrorFact(market.marketError)))
              }
              marketAvailable={marketAvailability}
              isLoading={market.isLoading}
              suggestions={reports.chartPreviewSuggestions}
              planBoxSuggestions={reports.chartPlanBoxSuggestions}
              planBoxSuppression={reports.planBoxSuppression}
              recognitionPreviews={recognition.recognitionPreviews}
              viewportFocusRequest={recognition.viewportFocusRequest}
              streamStatusLabel={resolveChartStatusLabel(market.streamStatus)}
              streamConnected={market.streamStatus === "connected"}
              isLoadingLevels={reports.isLoadingChartLevels}
              isLoadingHistory={market.isLoadingHistory}
              streamLastEventAt={market.streamLastEventAt}
              onLoadOlderBars={market.loadOlderBars}
              hasNewerBars={market.hasNewerBars}
              hasTrimmedRightEdge={market.hasTrimmedRightEdge}
              onLoadNewerBars={market.loadNewerBars}
              returnToLatestToken={returnToLatestToken}
              historyUnlockToken={market.historyUnlockToken}
              warmupShortfall={market.warmupShortfall}
              onIndicatorsChange={handleIndicatorsChange}
              assets={chartAssets.chartAssets}
              preferences={chartAssets.chartPreferences}
              onCreateAsset={chartAssets.createChartAsset}
              onUpdateAsset={chartAssets.updateChartAsset}
              onCommitMove={chartAssets.commitChartAssetMove}
              onDeleteAsset={chartAssets.deleteChartAsset}
              onDeleteAssets={chartAssets.deleteChartAssets}
              onSavePreference={chartAssets.saveChartPreference}
              onUndo={chartAssets.undoChartCommand}
              onRedo={chartAssets.redoChartCommand}
              canUndo={chartAssets.canUndoChartCommand}
              canRedo={chartAssets.canRedoChartCommand}
              saveError={chartAssets.chartAssetSaveError}
              assetSaveStates={chartAssets.chartAssetSaveStates}
              onRetrySave={chartAssets.retryChartAssetSave}
              retryingSave={chartAssets.retryingChartAssetSave}
              noticeMessage={workspaceNotice?.message ?? null}
              noticeTone={workspaceNotice?.tone}
              windowGaps={market.windowCoverage.holes}
              gapSourceUnavailable={marketUnavailable === true || marketLiveStatus === "attention"}
              suppressPersistentSourceBadge
              onOpenMarketData={onOpenMarketData ? handleOpenFocusedMarketData : undefined}
            />
          </>
        </section>
      )}
      <WorkspaceResearchDock
        recognition={recognition}
        report={reports.visibleReport}
        reports={reports.reports}
        selectedReportId={reports.selectedReportId}
        // 选中与"打开整页"是两件事：选中给画布建议定锚，打开才是进入报告页。
        // 点行 = **只选中**（右栏的建议立刻跟着切，人留在工作台）；进整页由行尾
        // 那个「打开」负责——这两个动作捆在一次点击上，想切建议的人必然被弹走。
        onSelectReport={handleSelectReport}
        reportDetailError={reports.reportDetailError}
        isLoadingReportDetail={reports.isLoadingReportDetail}
        onRetryReportDetail={reports.retryReportDetail}
        reportsError={reports.reportsError}
        onRetryReports={reports.retryReports}
        isLoadingReports={!reports.reportsLoaded}
        reportsTotal={reports.reportsTotal}
        hasMoreReports={reports.hasMoreReports}
        isLoadingMoreReports={reports.isLoadingMoreReports}
        onLoadMoreReports={reports.loadMoreReports}
        loadMoreReportsError={reports.loadMoreReportsError}
        activeTab={ui.researchTab}
        onActiveTabChange={ui.setResearchTab}
        isActive={isActive}
        onWidthTransitionEnd={handleWidthTransitionEnd}
        chartTimeframe={market.timeframe}
        chatAvailableModels={market.availableModels}
        chatVisionModels={market.chatVisionModels}
        chatDefaultModel={market.chatDefaultModel}
        chatSettingsLoadFailed={market.settingsLoadFailed}
        onRetryChatSettings={market.retryLoadSettings}
        chatPendingReference={chatPendingReference}
        onChatPendingReferenceConsumed={onChatPendingReferenceConsumed}
        isReportPreviewEnabled={reports.isReportPreviewEnabled}
        onToggleReportPreview={reports.toggleReportPreview}
        onOpenReport={handleOpenReport}
        onDeleteReport={reports.deleteReport}
        analysisProps={researchAnalysisProps}
        onOpenMarketData={onOpenMarketData}
      />

      <WorkspaceLazyModals
        technicalProps={{
          open: ui.isTechnicalInputsOpen,
          onOpenChange: ui.setIsTechnicalInputsOpen,
          selectedSymbolId,
          analysisTimeframe: analysis.analysisTimeframe,
          referenceTimeframes: analysis.referenceTimeframes,
          objectiveTimeframe: analysis.objectiveTimeframe,
          indicatorMode: analysis.indicatorMode,
          indicatorPreset: analysis.indicatorPreset,
          customIndicators: analysis.customIndicators,
        }}
        timeframeProps={{
          analysisTimeframe: analysis.analysisTimeframe,
          chartTimeframe: market.timeframe,
          onChartTimeframeChange: market.setTimeframe,
          onOpenChange: setIsTimeframeCatalogOpen,
          open: isTimeframeCatalogOpen,
        }}
        historyProps={{
          open: ui.isHistoryModalOpen,
          onOpenChange: ui.setIsHistoryModalOpen,
          reports: reports.referenceReports,
          selectedReportId: reports.referenceReportId,
          onSelect: analysis.selectReferenceReport,
          reportsError: reports.reportsError,
          onRetryReports: reports.retryReports,
          isLoadingReports: !reports.reportsLoaded,
        }}
      />
    </div>
  );
}

/**
 * 侧栏每 120ms 的报价会更新 App 的 `symbols`，AppShellView 随之整树重渲染；工作台并不读
 * 侧栏价格。memo 让这次渲染停在壳层，不把整套 hook 与图表子树再跑一遍（画布自身的数据更新
 * 仍会让工作台重渲染，那是必须的）。
 */
export const WorkspacePage = memo(WorkspacePageComponent);
