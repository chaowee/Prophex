/** 上下文容量的跨层形状；`chat-client` re-export，调用方不改变导入路径。 */

export interface ChatContextBreakdown {
  system_tokens: number;
  tools_tokens: number;
  message_tokens: number;
  other_tokens: number;
}

export interface ChatContextMeasured {
  seq: number | null;
  turn_id: string | null;
  step: number | null;
  prompt_tokens: number;
  cache_hit_tokens: number | null;
  cache_miss_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}

export interface ChatContextUsage {
  model: string;
  context_window: number;
  max_output_tokens: number;
  projection_threshold_tokens: number | null;
  projected_tokens: number;
  percent: number;
  basis: "provider+delta";
  breakdown: ChatContextBreakdown;
  cache_hit_pct: number | null;
  measured: ChatContextMeasured;
}
