/** Shared workflow type definitions consumed by both workspace and settings pages. */

import type { CoreWorkflowStep, RoleProfileId } from "@/generated/gateway-contracts";

/** 一次任务跑到哪了（网关 `stage_progress` 的镜像）。 */
export interface StageProgressResponse {
  completed_stages: number;
  total_stages: number;
  current_index: number;
  current_label: string | null;
  active_labels?: string[];
  current_note: string | null;
  current_started_at?: string | null;
  current_elapsed_ms: number;
  last_completed_label?: string | null;
  completed_labels: string[];
  degraded_labels: string[];
}

export interface WorkflowConfigResponse {
  // 字段与后端 WorkflowConfig 的实际返回一一对应，不混入 WorkflowDefaults 的超时字段
  core_steps: CoreWorkflowStep[];
  role_profile_id: RoleProfileId | null;
  debate_rounds: number;
  include_evaluator: boolean;
}
