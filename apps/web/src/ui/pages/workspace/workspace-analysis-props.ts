import type { WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import type { SymbolReadiness } from "./symbol-readiness";
import type { useWorkspaceController } from "./useWorkspaceController";

/**
 * 把分析操作台要的 props 从控制器那几组状态里挑出来。
 */
export function analysisPanelProps(input: {
  groups: Pick<ReturnType<typeof useWorkspaceController>, "analysis" | "market" | "reports" | "task" | "ui">;
  selectedSymbolId: string;
  /** 任务/行情就绪态的唯一出口，由 `useSymbolReadiness` 合并。 */
  readiness: SymbolReadiness;
  marketBlockHint?: string | null;
}): WorkspaceAnalysisWorkbenchProps {
  const { groups, selectedSymbolId, readiness, marketBlockHint = null } = input;
  const { analysis, reports, task, ui } = groups;
  return {
    symbol: selectedSymbolId,
    task: task.task,
    readiness,
    marketBlockHint,
    taskEvents: task.taskEvents,
    taskEventsUnavailable: task.taskEventsUnavailable,
    taskPollNotice: task.taskPollNotice,
    analysisTimeframe: analysis.analysisTimeframe,
    reference: reports.selectedReference,
    isStarting: task.isStarting,
    isCancelling: task.isCancelling,
    onAnalysisTimeframeChange: analysis.setAnalysisTimeframe,
    indicatorMode: analysis.indicatorMode,
    onIndicatorModeChange: analysis.setIndicatorMode,
    indicatorPreset: analysis.indicatorPreset,
    onIndicatorPresetChange: analysis.setIndicatorPreset,
    customIndicators: analysis.customIndicators,
    onCustomIndicatorsChange: analysis.setCustomIndicators,
    indicatorInstances: analysis.indicatorInstances,
    onOpenTechnicalInputs: () => ui.setIsTechnicalInputsOpen(true),
    position: analysis.position,
    onOpenHistory: () => ui.setIsHistoryModalOpen(true),
    onClearHistory: analysis.clearReferenceReport,
    onRetryTaskEvents: task.retryTaskEvents,
    referenceError: reports.referenceLevelsError,
    onRetryReference: reports.retryReferenceLevels,
    onStart: () => void analysis.startAnalysis(),
    onCancel: () => void analysis.cancelAnalysis(),
  };
}
