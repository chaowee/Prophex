import { GATEWAY_FIELD_BOUNDS } from "@/generated/gateway-contracts";

// 数值行的限值与文案：`title` / `description` 供面板渲染与「已修正到」通知共用。
// 上界及同步间隔区间直接引用 OpenAPI 自动生成的 `GATEWAY_FIELD_BOUNDS`，消除手工抄写分叉。
export const WORKFLOW_TIMEOUT_LIMITS = {
  queue_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.queue_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.queue_timeout_seconds.max,
    step: 10,
    fallback: 60,
    recommended: "60",
    title: "排队超时（秒）",
    description: "",
  },
  provider_request_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.provider_request_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.provider_request_timeout_seconds.max,
    step: 10,
    fallback: 1800,
    recommended: "1800",
    title: "DeepSeek 请求超时（秒）",
    description: "单次调用",
  },
  analysis_global_timeout_seconds: {
    min: GATEWAY_FIELD_BOUNDS.analysis_global_timeout_seconds.min,
    max: GATEWAY_FIELD_BOUNDS.analysis_global_timeout_seconds.max,
    step: 60,
    fallback: 7200,
    recommended: "7200",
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
    fallback: 30,
    recommended: "30",
    title: "网关状态同步间隔（秒）",
    description: "侧栏自选与诊断状态的后台同步周期",
  },
} as const;

export type SystemIntervalField = keyof typeof SYSTEM_INTERVAL_LIMITS;
