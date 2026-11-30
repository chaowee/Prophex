import type { OutputLanguage } from "@/generated/gateway-contracts";
import type { CreateTaskPayload } from "@/generated/gateway-request-contracts";
import { fetchGatewayJson, GatewayRequestError } from "@/ui/lib/gateway-client";
import type { StageProgressResponse, WorkflowConfigResponse } from "@/ui/lib/workflow-types";

export interface TaskResponse {
  task_id: string;
  symbol: string;
  output_language: OutputLanguage;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  workflow_snapshot: WorkflowConfigResponse;
  active_stage: string | null;
  stage_progress: StageProgressResponse;
  report_id: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  cancel_requested_at: string | null;
  restart_count: number;
  queue_position: number | null;
  queue_capacity: number;
  estimated_wait_seconds: number | null;
  risk_per_trade?: string | number | null;
}

export interface RuntimeEventResponse {
  seq: number;
  event_type: string;
  task_id: string;
  session_id: string;
  created_at: string;
  payload: Record<string, unknown>;
}

interface CreateTaskResponse {
  task_id: string;
  output_language: OutputLanguage;
  status: TaskResponse["status"];
  workflow_snapshot: WorkflowConfigResponse;
}

export async function createTask(payload: CreateTaskPayload) {
  try {
    const response = await fetchGatewayJson<{ data: CreateTaskResponse }>("/api/v1/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    return response.data;
  } catch (error) {
    const rawDetail =
      error instanceof GatewayRequestError && typeof error.detail === "object" && error.detail !== null
        ? (error.detail as { detail?: unknown; task_id?: unknown; status?: unknown })
        : undefined;
    const detail =
      rawDetail && typeof rawDetail.detail === "object" && rawDetail.detail !== null
        ? (rawDetail.detail as { task_id?: unknown; status?: unknown })
        : rawDetail;
    if (error instanceof GatewayRequestError && error.status === 409 && typeof detail?.task_id === "string") {
      // 服务端状态原样透传（completed/failed 不许被编造成 running）。
      // 认不出来的状态**不是** running：那是一个我们不知道的东西，编一个出来就等于让界面说谎。
      const knownStatuses = new Set<TaskResponse["status"]>(["queued", "running", "completed", "failed", "cancelled"]);
      const status = detail.status;
      if (typeof status !== "string" || !knownStatuses.has(status as TaskResponse["status"])) {
        throw error;
      }
      return {
        task_id: detail.task_id,
        output_language: payload.output_language ?? "zh-CN",
        status: status as TaskResponse["status"],
        workflow_snapshot: {
          core_steps: payload.workflow.core_steps ?? [],
          role_profile_id: payload.workflow.role_profile_id ?? "long_short_split",
          debate_rounds: payload.workflow.debate_rounds ?? 1,
          include_evaluator: payload.workflow.include_evaluator ?? true,
        },
      };
    }
    throw error;
  }
}

export async function loadTask(taskId: string, options?: { signal?: AbortSignal }): Promise<TaskResponse> {
  const response = await fetchGatewayJson<{ data: TaskResponse }>(
    `/api/v1/tasks/${encodeURIComponent(taskId)}`,
    options,
  );
  return response.data;
}

export async function loadActiveTask(symbol: string, options?: { signal?: AbortSignal }): Promise<TaskResponse | null> {
  const response = await fetchGatewayJson<{ data: TaskResponse | null }>(
    `/api/v1/tasks/active?symbol=${encodeURIComponent(symbol)}`,
    options,
  );
  return response.data;
}

export async function cancelTask(taskId: string): Promise<TaskResponse> {
  const response = await fetchGatewayJson<{ data: TaskResponse }>(
    `/api/v1/tasks/${encodeURIComponent(taskId)}/cancel`,
    { method: "POST" },
  );
  return response.data;
}

export async function loadTaskEvents(
  taskId: string,
  afterSeq = 0,
  options?: { signal?: AbortSignal },
): Promise<RuntimeEventResponse[]> {
  const response = await fetchGatewayJson<{ data: { items: RuntimeEventResponse[] } }>(
    `/api/v1/tasks/${encodeURIComponent(taskId)}/events?after_seq=${afterSeq}`,
    options,
  );
  return response.data.items;
}
