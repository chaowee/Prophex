import type { AnalysisTimeframe, OutputLanguage } from "@/generated/gateway-contracts";
import { buildAnalysisSteps, type AnalysisProgressStep } from "@/ui/domains/analysis/analysis-progress-steps";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";

import { PRIMARY_TIMEFRAME_OPTIONS } from "./constants";
import type { RuntimeEventResponse, TaskResponse } from "@/ui/domains/workspace/task-client";
import { formatTaskElapsed, resolveTaskTotalElapsed, resolveVisibleTaskElapsed } from "./utils";
import { isActiveTask } from "./workspace-controller-utils";

type AnalysisWorkbenchView = {
  running: boolean;
  cancellationPending: boolean;
  elapsed: string;
  taskEventsSuffix: string;
  progressSteps: AnalysisProgressStep[];
  degradedInputCount: number;
  degradedContentCount: number;
  completedStepCount: number;
  totalElapsed: number | null;
  isPrimaryTimeframe: boolean;
};

/** 分析工作台的只读读数：从任务/步骤派生，不读 DOM、不写状态。 */
export function buildAnalysisWorkbenchView(input: {
  task: TaskResponse | null;
  taskEvents: RuntimeEventResponse[];
  taskEventsUnavailable?: boolean;
  analysisTimeframe: AnalysisTimeframe;
  language?: OutputLanguage;
}): AnalysisWorkbenchView {
  const { task, taskEvents, taskEventsUnavailable, analysisTimeframe } = input;
  const language = input.language ?? currentUiLanguage();
  const eventsUnavailable = taskEventsUnavailable ?? false;
  const running = isActiveTask(task);
  const cancellationPending = task?.status === "cancelled" && task.finished_at === null;
  const elapsed = formatTaskElapsed(resolveVisibleTaskElapsed(task?.stage_progress, task?.status, task?.finished_at));
  const taskEventsSuffix = taskEvents.length
    ? translate(" · {count} 条", language, { count: taskEvents.length })
    : eventsUnavailable
      ? translate(" · 这次没读到", language)
      : "";
  // 那一步的 N/M **由折叠后的这几格数出来**：网关的 `total_stages` 数的是没折叠的轮次阶段
  // （`long_round_1`、`short_round_1`、`judge_round_1`…各算一个），照它写就会和上面那行对不上。
  const progressSteps = task
    ? buildAnalysisSteps(task.workflow_snapshot, task.stage_progress, language, { taskActive: running })
    : [];
  // 降级按 label 拆输入/内容；data_gathering 是输入降级，其余是内容降级。
  // 用 label 数而不是折叠后的步骤数：同一轮的两个降级论证折进一格时，
  // "2 步降级"仍然是两个真实阶段，不能因为界面折叠少算一个。
  const degradedLabels = task?.stage_progress.degraded_labels ?? [];
  const degradedInputCount = degradedLabels.filter((label) => label === "data_gathering").length;
  const degradedContentCount = degradedLabels.length - degradedInputCount;
  const completedStepCount = progressSteps.filter((step) => step.state === "done" || step.state === "degraded").length;
  const totalElapsed = resolveTaskTotalElapsed(task);
  // 主档以外的周期被选中时（2h/6h/8h/12h/3d），行内那 6 个按钮里没有一个是"当前"——这一格的
  // 选中状态就会看不见。所以由「更多」替它显示出来：它本来就开着列了全部 11 个周期的那张浮层，
  // 用的也是同一套语言（solid + aria-pressed）。
  const isPrimaryTimeframe = PRIMARY_TIMEFRAME_OPTIONS.some((option) => option.id === analysisTimeframe);
  return {
    running,
    cancellationPending,
    elapsed,
    taskEventsSuffix,
    progressSteps,
    degradedInputCount,
    degradedContentCount,
    completedStepCount,
    totalElapsed,
    isPrimaryTimeframe,
  };
}
