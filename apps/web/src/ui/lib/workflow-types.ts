/** Shared workflow type definitions consumed by both workspace and settings pages. */

import type { StageProgress, WorkflowConfig } from "@/generated/gateway-response-contracts";

/** 一次任务跑到哪了（网关 `stage_progress` 的镜像）。 */
export type StageProgressResponse = StageProgress;

export type WorkflowConfigResponse = WorkflowConfig;
