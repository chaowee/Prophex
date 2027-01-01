import { useCallback, useMemo, useRef } from "react";
import type { Dispatch, SetStateAction } from "react";

import type {
  AnalysisTimeframe,
  CoreWorkflowStep,
  IndicatorId,
  IndicatorMode,
  IndicatorPresetId,
  OutputLanguage,
} from "@/generated/gateway-contracts";
import type { PositionCapitalState } from "@/ui/domains/trading-profile/trading-profile-types";
import { gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useNotify } from "@/ui/notifications/notification-contract";
import { readChartLayerView } from "@/ui/domains/workspace/chart-panel/chart-layers-hidden";
import { cancelTask, createTask, loadTask, type TaskResponse } from "@/ui/domains/workspace/task-client";
import type { WorkflowConfigResponse } from "@/ui/lib/workflow-types";
import { isActiveTask } from "./workspace-controller-utils";

type PositionInputsState = {
  accountCapital: string;
  riskPerTrade: string;
  riskNumber?: number | null;
};

type Options = {
  analysisTimeframe: AnalysisTimeframe;
  customIndicators?: Array<{ type: IndicatorId; params: number[] }>;
  indicatorMode?: IndicatorMode;
  indicatorPreset?: IndicatorPresetId;
  isCancelling: boolean;
  isStarting: boolean;
  objectiveTimeframe: AnalysisTimeframe | null;
  outputLanguage: OutputLanguage;
  positionInputs: PositionInputsState;
  positionState: PositionCapitalState;
  referenceReportId: string;
  referenceTimeframes: AnalysisTimeframe[];
  selectedSymbolId: string;
  setIsCancelling: (active: boolean, taskId?: string) => void;
  setIsHistoryModalOpen: Dispatch<SetStateAction<boolean>>;
  setIsStarting: (active: boolean, symbol?: string) => void;
  setReferenceReportId: Dispatch<SetStateAction<string>>;
  setTask: Dispatch<SetStateAction<TaskResponse | null>>;
  registerTask?: (task: TaskResponse) => void;
  task: TaskResponse | null;
};

function buildSeededTask(input: {
  taskId: string;
  symbol: string;
  outputLanguage: OutputLanguage;
  status: "queued" | "running";
  snapshot: WorkflowConfigResponse;
  nowIso: string;
}): TaskResponse {
  return {
    task_id: input.taskId,
    symbol: input.symbol,
    output_language: input.outputLanguage,
    risk_per_trade: null,
    status: input.status,
    workflow_snapshot: input.snapshot,
    active_stage: null,
    stage_progress: {
      completed_stages: 0,
      total_stages: input.snapshot.core_steps.length,
      current_index: 0,
      current_label: null,
      current_note: null,
      current_elapsed_ms: 0,
      completed_labels: [],
      active_labels: [],
      degraded_labels: [],
      current_started_at: null,
      last_completed_label: null,
    },
    report_id: null,
    error: null,
    created_at: input.nowIso,
    updated_at: input.nowIso,
    queued_at: input.nowIso,
    started_at: null,
    finished_at: null,
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 0,
    estimated_wait_seconds: null,
  };
}

export function useWorkspaceAnalysisActions(options: Options) {
  const {
    analysisTimeframe,
    customIndicators = [],
    indicatorMode = "preset",
    indicatorPreset = "balanced",
    isCancelling,
    isStarting,
    objectiveTimeframe,
    outputLanguage,
    positionInputs,
    positionState,
    referenceReportId,
    referenceTimeframes,
    selectedSymbolId,
    setIsCancelling,
    setIsHistoryModalOpen,
    setIsStarting,
    setReferenceReportId,
    setTask,
    registerTask,
    task,
  } = options;
  const notify = useNotify();
  const selectedSymbolIdRef = useRef(selectedSymbolId);
  selectedSymbolIdRef.current = selectedSymbolId;

  const workflow = useMemo<WorkflowConfigResponse>(() => {
    // 分析步骤是产品的方法，不是每次可勾的选项：工作台固定跑完整管线，
    // 只有仓位随本次输入追加。API 仍接受任意 `core_steps`，脚本可自定义。
    const steps: CoreWorkflowStep[] = ["technical", "sentiment", "debate", "judge"];
    if (positionState === "valid") steps.push("position");
    return {
      core_steps: steps,
      role_profile_id: "long_short_split",
      debate_rounds: 1,
      include_evaluator: true,
    };
  }, [positionState]);

  const selectReferenceReport = useCallback(
    (reportId: string) => {
      setReferenceReportId(reportId);
      setIsHistoryModalOpen(false);
    },
    [setIsHistoryModalOpen, setReferenceReportId],
  );

  const clearReferenceReport = useCallback(() => {
    setReferenceReportId("");
  }, [setReferenceReportId]);

  const startAnalysis = useCallback(async () => {
    if (!selectedSymbolId || isStarting || isActiveTask(task)) return;
    // 按钮在 invalid 时已经 disabled；这里是程序化调用/竞态的保险，不再重复一句 toast。
    if (positionState === "invalid") return;
    const positionEnabled = positionState === "valid";
    const resolvedRiskNumber =
      positionInputs.riskNumber !== undefined
        ? positionInputs.riskNumber
        : (() => {
            const trimmedRisk = positionInputs.riskPerTrade.trim();
            if (!/^\d+(?:\.\d+)?$/.test(trimmedRisk)) return null;
            const numericRisk = Number(trimmedRisk);
            return Number.isFinite(numericRisk) && numericRisk > 0 && numericRisk <= 100 ? numericRisk : null;
          })();
    const targetSymbol = selectedSymbolId;

    setIsStarting(true, targetSymbol);
    try {
      const created = await createTask({
        symbol: targetSymbol,
        output_language: outputLanguage,
        timeframe: analysisTimeframe,
        // 参考集随分析尺度推导，界面总是显式带上。
        reference_timeframes: referenceTimeframes,
        // TP2 的来源周期：界面总是显式带上（1w 为 null，网关也知道没有更高档）。
        objective_timeframe: objectiveTimeframe,
        workflow,
        reference_report_id: referenceReportId || null,
        // 分析不跑检测：请求里没有检测参数。
        // 仓位带本金 + 本次单笔风险；未填本金时也透传本次单笔风险覆盖。
        risk_per_trade: resolvedRiskNumber,
        indicator_mode: indicatorMode,
        indicator_preset: indicatorMode === "preset" ? indicatorPreset : null,
        custom_indicators: indicatorMode === "custom" ? customIndicators : null,
        price_scale: readChartLayerView().yAxisMode === "log" ? "log" : "linear",
        position_inputs: positionEnabled
          ? {
              account_capital: positionInputs.accountCapital,
              risk_per_trade: positionInputs.riskPerTrade,
            }
          : null,
      });
      notify.dismissByKey("analysis.start");
      // 上面那一步成功 = 任务**已经在网关那边建起来了**。之后这次读状态失败，
      // 说的必须是"没读回状态"，不是"启动失败"——后者会让用户以为什么都没发生，然后重复提交。
      try {
        const nextTask = await loadTask(created.task_id);
        if (registerTask) {
          registerTask(nextTask);
        } else if (selectedSymbolIdRef.current === targetSymbol) {
          setTask(nextTask);
        }
      } catch (cause) {
        const seededStatus = created.status ?? "queued";
        if (seededStatus === "queued" || seededStatus === "running") {
          const snapshot = created.workflow_snapshot ?? workflow;
          // 首帧读详情失败仍为任务建立本地占位条目，无论中途是否切标的都由壳层轮询接管补齐真状态。
          const seeded = buildSeededTask({
            taskId: created.task_id,
            symbol: targetSymbol,
            outputLanguage: created.output_language ?? outputLanguage,
            status: seededStatus,
            snapshot,
            nowIso: new Date().toISOString(),
          });
          if (registerTask) {
            registerTask(seeded);
          } else if (selectedSymbolIdRef.current === targetSymbol) {
            setTask(seeded);
          }
        }
        // 通知存事实：句子在视口按当前界面语言组装（原因也是事实，嵌套解析）。
        notify.error(
          {
            kind: "key",
            zh: "{reason}——任务已经建起来了，稍后会在任务列表里出现。",
            params: { reason: gatewayErrorFact(cause, "任务状态") },
          },
          {
            key: "analysis.start",
            scope: "workspace",
          },
        );
      }
    } catch (cause) {
      notify.error(gatewayErrorFact(cause, "分析任务"), {
        key: "analysis.start",
        scope: "workspace",
      });
    } finally {
      setIsStarting(false, targetSymbol);
    }
  }, [
    analysisTimeframe,
    customIndicators,
    indicatorMode,
    indicatorPreset,
    isStarting,
    notify,
    objectiveTimeframe,
    outputLanguage,
    positionInputs,
    positionState,
    referenceReportId,
    referenceTimeframes,
    registerTask,
    selectedSymbolId,
    setIsStarting,
    setTask,
    task,
    workflow,
  ]);

  const cancelAnalysis = useCallback(async () => {
    if (!task || isCancelling) return;
    const targetTaskId = task.task_id;
    const targetSymbol = task.symbol ?? selectedSymbolId;
    setIsCancelling(true, targetTaskId);
    try {
      const cancelled = await cancelTask(targetTaskId);
      if (registerTask) {
        registerTask(cancelled);
      } else if (selectedSymbolIdRef.current === targetSymbol) {
        setTask(cancelled);
      }
      notify.dismissByKey("analysis.cancel");
    } catch (cause) {
      notify.error(gatewayErrorFact(cause, "分析任务"), {
        key: "analysis.cancel",
        scope: "workspace",
      });
    } finally {
      setIsCancelling(false, targetTaskId);
    }
  }, [isCancelling, notify, registerTask, selectedSymbolId, setIsCancelling, setTask, task]);
  return {
    workflow,
    selectReferenceReport,
    clearReferenceReport,
    startAnalysis,
    cancelAnalysis,
  };
}
