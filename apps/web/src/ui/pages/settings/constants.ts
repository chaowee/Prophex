import { GATEWAY_FIELD_BOUNDS, WORKFLOW_DEFAULT_SECONDS } from "@/generated/gateway-contracts";

// 数值行的限值与默认值直接引用自动生成的网关契约真源，消除手工抄写分叉。
export const WORKFLOW_TIMEOUT_LIMITS = {
  queue_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.queue_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.queue_timeout_seconds.max,
    step: 10,
    fallback: WORKFLOW_DEFAULT_SECONDS.queue_timeout_seconds,
    recommended: String(WORKFLOW_DEFAULT_SECONDS.queue_timeout_seconds),
    title: "排队超时（秒）",
    description: "",
  },
  provider_request_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.provider_request_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.provider_request_timeout_seconds.max,
    step: 10,
    fallback: WORKFLOW_DEFAULT_SECONDS.provider_request_timeout_seconds,
    recommended: String(WORKFLOW_DEFAULT_SECONDS.provider_request_timeout_seconds),
    title: "DeepSeek 请求超时（秒）",
    description: "单次调用",
  },
  analysis_global_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.analysis_global_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.analysis_global_timeout_seconds.max,
    step: 60,
    fallback: WORKFLOW_DEFAULT_SECONDS.analysis_global_timeout_seconds,
    recommended: String(WORKFLOW_DEFAULT_SECONDS.analysis_global_timeout_seconds),
    title: "分析全局超时（秒）",
    description: "硬截止",
  },
} as const;

export type WorkflowTimeoutField = keyof typeof WORKFLOW_TIMEOUT_LIMITS;

export const SYSTEM_INTERVAL_LIMITS = {
  gateway_sync_interval_seconds: {
    min: GATEWAY_FIELD_BOUNDS.gateway_sync_interval_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.gateway_sync_interval_seconds.max,
    step: 5,
    fallback: WORKFLOW_DEFAULT_SECONDS.gateway_sync_interval_seconds,
    recommended: String(WORKFLOW_DEFAULT_SECONDS.gateway_sync_interval_seconds),
    title: "网关状态同步间隔（秒）",
    description: "侧栏自选与诊断状态的后台同步周期",
  },
} as const;

export type SystemIntervalField = keyof typeof SYSTEM_INTERVAL_LIMITS;
