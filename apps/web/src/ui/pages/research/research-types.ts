import type { ResearchSourceHealth, ResearchSyncJobSourceStatus } from "@/generated/gateway-contracts";

export const RESEARCH_SOURCE_HEALTH_LABELS: Record<ResearchSourceHealth, string> = {
  ok: "已同步",
  cached: "本地缓存",
  region_restricted: "当前出口受限",
  rate_limited: "限流冷却中",
  error: "同步异常",
  never_synced: "尚未同步",
};

export const RESEARCH_SYNC_JOB_SOURCE_LABELS: Record<ResearchSyncJobSourceStatus, string> = {
  pending: "等待",
  running: "进行中",
  ok: "完成",
  skipped: "已是最新",
  error: "失败",
  cancelled: "已取消",
};
