import { useCallback, useEffect, useState } from "react";

import type { IndicatorMode, IndicatorPresetId } from "@/generated/gateway-contracts";
import { useNotify } from "@/ui/notifications/notification-contract";
import { EMPTY_INSTANCES } from "@/ui/domains/workspace/chart-panel/chart-types";
import {
  useAnalysisCustomIndicators,
  useAnalysisIndicatorMode,
  useAnalysisIndicatorPreset,
  writeAnalysisCustomIndicators,
  writeAnalysisIndicatorMode,
  writeAnalysisIndicatorPreset,
} from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import type { IndicatorSpecPayload } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { useAnalysisPeriodSelection } from "./use-analysis-period-selection";
import { useChartAssets } from "./use-chart-objects";
import { usePositionProfile } from "./use-position-profile";
import { useWorkspaceAnalysisActions } from "./use-workspace-analysis-actions";
import { useWorkspaceMarketData } from "./use-workspace-market-data";
import { useWorkspaceReportRail } from "./use-workspace-report-rail";
import { useWorkspaceTask } from "./use-workspace-task";
import {
  DEFAULT_RESEARCH_TAB,
  type ResearchTab,
  type UseWorkspaceControllerOptions,
} from "./workspace-controller-types";

/**
 * 工作台控制器的**组合层**：只决定"谁持有哪一切"，不自己实现任何域。
 *
 * 四个子控制器各管一件事：行情（`market`）、画布图层（`chartAssets`）、
 * 报告域（`reportRail`，含清单/详情/引用/建议/删除）、任务域（`taskState`）。
 * 它们之间的接触面只有两条，且都是单向的：
 * - 任务落地 → "这份报告该重读了"（`onTaskSettled`，报告域收）；
 * - 分析动作需要本次引用报告与在飞旗标（报告域与任务域各给一格）。
 * 其余状态（周期、仓位输入、研究区 tab、浮层开关）住在本层。
 */
export function useWorkspaceController({
  selectedSymbolId,
  isActive,
  tacticalRuntime,
  warmupBars,
  indicatorInstances = EMPTY_INSTANCES,
  gatewayFailure = null,
  marketLive,
  marketUnavailable = null,
  gapSourceUnavailable = false,
}: UseWorkspaceControllerOptions) {
  const notify = useNotify();
  const market = useWorkspaceMarketData({
    isActive,
    selectedSymbolId,
    warmupBars,
    gatewayFailure,
    marketLive,
    marketUnavailable,
    gapSourceUnavailable,
  });
  const chartAssets = useChartAssets(selectedSymbolId);
  // 分析周期与参考周期是同一组刻度，所以由同一个 hook 持有（换主周期要整组重置）。
  // 目标周期由它从分析周期派生，不是状态。
  const period = useAnalysisPeriodSelection("4h");
  const [researchTab, setResearchTab] = useState<ResearchTab>(DEFAULT_RESEARCH_TAB);
  const [isHistoryModalOpen, setIsHistoryModalOpen] = useState(false);
  // 一个入口、一份 open 态：清单与对照同住「技术输入」那一层浮层。
  const [isTechnicalInputsOpen, setIsTechnicalInputsOpen] = useState(false);
  const openReportTab = useCallback(() => setResearchTab("report"), []);
  const reportRail = useWorkspaceReportRail({
    selectedSymbolId,
    openReportTab,
  });
  const {
    group: taskState,
    task,
    setTask,
    registerTask,
    isStarting,
    setIsStarting,
    isCancelling,
    setIsCancelling,
  } = useWorkspaceTask({ selectedSymbolId, tacticalRuntime, onTaskSettled: reportRail.handleTaskSettled });
  const indicatorMode = useAnalysisIndicatorMode();
  const setIndicatorMode = useCallback((mode: IndicatorMode) => {
    writeAnalysisIndicatorMode(mode);
  }, []);
  const indicatorPreset = useAnalysisIndicatorPreset();
  const setIndicatorPreset = useCallback((preset: IndicatorPresetId) => {
    writeAnalysisIndicatorPreset(preset);
  }, []);
  const customIndicators = useAnalysisCustomIndicators();
  const setCustomIndicators = useCallback((specs: IndicatorSpecPayload[]) => {
    writeAnalysisCustomIndicators(specs);
  }, []);
  const positionProfile = usePositionProfile();
  const actions = useWorkspaceAnalysisActions({
    analysisTimeframe: period.analysisTimeframe,
    customIndicators,
    indicatorMode,
    indicatorPreset,
    isCancelling,
    isStarting,
    outputLanguage: market.outputLanguage,
    positionInputs: positionProfile.position,
    positionState: positionProfile.position.state,
    referenceReportId: reportRail.referenceReportId,
    referenceTimeframes: period.referenceTimeframes,
    objectiveTimeframe: period.objectiveTimeframe,
    selectedSymbolId,
    setIsCancelling,
    setIsHistoryModalOpen,
    setIsStarting,
    setReferenceReportId: reportRail.setReferenceReportId,
    setTask,
    registerTask,
    task,
  });

  useEffect(() => {
    notify.dismissByScope("workspace");
  }, [notify, selectedSymbolId]);

  return {
    // market 子控制器整组透出，不在这里重复声明字段。
    market: {
      ...market,
      chatDefaultModel: market.defaultModel,
      refreshMarket: () => {
        market.refreshChart(true);
        market.refreshDetail(true);
      },
    },
    // 图层子控制器同样整组透出。
    chartAssets,
    reports: reportRail.group,
    task: { ...taskState, workflow: actions.workflow },
    analysis: {
      // 分析周期/参考周期与派生出的目标周期由同一个 hook 给出，整组交给分析面板。
      ...period,
      indicatorMode,
      setIndicatorMode,
      indicatorPreset,
      setIndicatorPreset,
      customIndicators,
      setCustomIndicators,
      indicatorInstances,
      position: positionProfile.position,
      selectReferenceReport: actions.selectReferenceReport,
      clearReferenceReport: actions.clearReferenceReport,
      startAnalysis: actions.startAnalysis,
      cancelAnalysis: actions.cancelAnalysis,
    },
    ui: {
      researchTab,
      setResearchTab,
      isHistoryModalOpen,
      setIsHistoryModalOpen,
      isTechnicalInputsOpen,
      setIsTechnicalInputsOpen,
    },
  };
}
