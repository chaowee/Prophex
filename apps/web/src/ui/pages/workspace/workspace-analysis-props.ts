import type { WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import type { SymbolReadiness } from "./symbol-readiness";
import type { useWorkspaceController } from "./useWorkspaceController";

/**
 * 把分析操作台要的三组 props 从控制器那几组状态里挑出来。
 */
export function analysisPanelProps(input: {
  groups: Pick<ReturnType<typeof useWorkspaceController>, "analysis" | "reports" | "task" | "ui">;
  selectedSymbolId: string;
  /** 任务/行情就绪态的唯一出口，由 `useSymbolReadiness` 合并。 */
  readiness: SymbolReadiness;
  marketBlockHint?: string | null;
}): WorkspaceAnalysisWorkbenchProps {
  const { groups, selectedSymbolId, readiness, marketBlockHint = null } = input;
  const { analysis, reports, task, ui } = groups;
  return {
    task: {
      symbol: selectedSymbolId,
      task: task.task,
      readiness,
      marketBlockHint,
      taskEvents: task.taskEvents,
      taskEventsUnavailable: task.taskEventsUnavailable,
      taskPollNotice: task.taskPollNotice,
      isStarting: task.isStarting,
      isCancelling: task.isCancelling,
      onRetryTaskEvents: task.retryTaskEvents,
      onStart: () => void analysis.startAnalysis(),
      onCancel: () => void analysis.cancelAnalysis(),
    },
    analysis: {
      analysisTimeframe: analysis.analysisTimeframe,
      reference: reports.selectedReference,
      referenceError: reports.referenceLevelsError,
      onRetryReference: reports.retryReferenceLevels,
      onAnalysisTimeframeChange: analysis.setAnalysisTimeframe,
      position: analysis.position,
      onOpenHistory: () => ui.setIsHistoryModalOpen(true),
      onClearHistory: analysis.clearReferenceReport,
    },
    indicators: {
      indicatorMode: analysis.indicatorMode,
      onIndicatorModeChange: analysis.setIndicatorMode,
      indicatorPreset: analysis.indicatorPreset,
      onIndicatorPresetChange: analysis.setIndicatorPreset,
      customIndicators: analysis.customIndicators,
      onCustomIndicatorsChange: analysis.setCustomIndicators,
      indicatorInstances: analysis.indicatorInstances,
      onOpenTechnicalInputs: () => ui.setIsTechnicalInputsOpen(true),
    },
  };
}
