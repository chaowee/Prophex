import { currentUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { formatStageLabel, ROUND_STAGE_FAMILIES } from "@/ui/lib/presentation";
import type { StageProgressResponse, WorkflowConfigResponse } from "@/ui/lib/workflow-types";

export interface AnalysisProgressStep {
  /** 阶段 id（与 stage_progress 的 label 对应） */
  id: string;
  /** 已按当前界面语言格式化的阶段名（渲染点不再二次翻译）。 */
  label: string;
  state: "done" | "active" | "pending" | "degraded";
}

/** 轮次阶段的 `stage_id` 家族只有一份名单（`presentation`）；这里按归属拆开：裁判那族归「裁判综合」。 */
const JUDGE_STAGE_FAMILY = "judge_round" as const;
const DEBATE_STAGE_FAMILIES = ROUND_STAGE_FAMILIES.filter((family) => family !== JUDGE_STAGE_FAMILY);

function stageOwnsLabel(stageId: string, label: string): boolean {
  const normalized = label.toLowerCase();
  if (stageId === "debate") {
    return DEBATE_STAGE_FAMILIES.some((prefix) => normalized.startsWith(prefix));
  }
  if (stageId === "judge") {
    return normalized.startsWith(JUDGE_STAGE_FAMILY);
  }
  return normalized === stageId;
}

/**
 * 顶层阶段链：[data_gathering, technical_facts, ...core_steps, final_report, evaluator]。
 * debate 折叠为单个步骤、judge 折叠为「裁判综合」（都不展开轮次）。
 * 状态判定：active > degraded > done > pending。
 * 后端 `active_labels` 是当前并发在飞阶段的权威集合；评估器触发第二轮重做时，
 * 重跑阶段再次进入 `active_labels`，优先级高于首轮的 `degraded`/`done`，保证进度不会倒退或卡死。
 * `evaluator` 恒在：网关的两个校验器把 `include_evaluator=False` 显式 warn 后改回 True
 * （`models/settings.py` 与 `models/tasks.py`），所以这里分支不出来的那一格并不存在。
 */
export function buildAnalysisSteps(
  workflow: WorkflowConfigResponse,
  progress: StageProgressResponse,
  language: OutputLanguage = currentUiLanguage(),
  options?: { taskActive?: boolean },
): AnalysisProgressStep[] {
  const chain: string[] = ["data_gathering", "technical_facts", ...workflow.core_steps, "final_report", "evaluator"];

  const taskActive = options?.taskActive ?? true;
  const degraded = progress.degraded_labels.map((label) => label.toLowerCase());
  const completed = progress.completed_labels.map((label) => label.toLowerCase());
  const current = progress.current_label?.toLowerCase() ?? null;
  const explicitActive = (progress.active_labels ?? []).map((label) => label.toLowerCase()).filter(Boolean);
  const inFlightLabels = !taskActive
    ? []
    : explicitActive.length > 0
      ? explicitActive
      : current !== null &&
          current !== progress.last_completed_label?.toLowerCase() &&
          !degraded.includes(current) &&
          !completed.includes(current)
        ? [current]
        : [];

  return chain.map((id) => {
    let state: AnalysisProgressStep["state"] = "pending";
    if (inFlightLabels.some((label) => stageOwnsLabel(id, label))) {
      state = "active";
    } else if (degraded.some((label) => stageOwnsLabel(id, label))) {
      state = "degraded";
    } else if (completed.some((label) => stageOwnsLabel(id, label))) {
      state = "done";
    }
    return { id, label: formatStageLabel(id, language), state };
  });
}
