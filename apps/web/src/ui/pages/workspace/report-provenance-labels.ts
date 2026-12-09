/**
 * 报告输入溯源词表：降级原因码与画布证据台账状态/不可用原因。
 *
 * 从 `report-quality-labels.ts` 独立拆分，保持单文件职责聚焦且远低于行数上限。
 */
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import { MARKET_DERIVATIVES_PARTIAL_LABEL } from "@/ui/lib/presentation";

/** 降级原因码 → 中文。未知码原样带出来，不替网关编一个原因。 */
export const DEGRADATION_REASON_LABELS: Record<string, string> = {
  market_derivatives_partial: MARKET_DERIVATIVES_PARTIAL_LABEL,
  asset_timeframe_unavailable: "资产周期数据不足",
  position_inputs_missing: "未提供本次本金，跳过仓位换算",
  position_risk_missing: "缺少单笔风险参数，跳过仓位换算",
  provider_timeout: "模型调用超时",
  provider_parse_failure: "模型输出无法解析为合法 JSON",
  provider_http_error: "模型接口返回 HTTP 错误",
  provider_network_error: "模型接口网络连接失败",
  persona_execution_failed: "角色执行失败",
  direction_anchor_conflict: "角色结论方向与系统锚定方向冲突",
  sentiment_states_mismatch: "情绪四状态与确定性证据不一致",
  data_gaps_mismatch: "声明的数据缺口与实际缺失源不一致",
  missing_sections: "模型未给出分节，已用正文开头回退",
  empty_sections: "正文分节为空，已用正文开头回退",
  invalid_section_item: "正文分节条目格式不合法",
  missing_risks: "模型未给出风险项",
  invalid_risks: "风险项格式不合法",
  invalid_cited_asset_ids: "画布引用格式不合法",
  invalid_key_points: "论点列表格式不合法",
  invalid_key_point_item: "单条论点格式不合法",
  invalid_key_point_evidence: "论点未引用已知输入来源",
  invalid_key_point_weight: "论点权重超出有效范围",
  invalid_persona: "角色标识不合法",
  invalid_direction: "方向字段不合法，已回退为中性",
  invalid_confidence: "置信度超出有效范围",
  invalid_data_gaps: "数据缺口字段格式不合法",
  invalid_generated_at: "生成时间格式不合法",
  invalid_data_source_item: "来源声明条目格式不合法",
  invalid_data_source: "声明了契约外的输入来源",
  missing_sentiment_states: "未给出情绪四状态判定",
  invalid_sentiment_states: "情绪四状态包含非法枚举值",
  invalid_winner: "裁决胜出方向不合法",
  invalid_selected_plan: "选定方案标识格式不合法",
  selected_plan_unknown: "选定了菜单外的不存在方案",
  selected_plan_direction_mismatch: "选定方案方向与裁决方向不一致",
  missing_narrative: "缺少正文叙述",
  missing_reasoning: "缺少推理说明",
  insufficient_reasoning: "推理说明过短",
  missing_judge_fatal_flaw: "未点明多空致命硬伤",
  missing_data_sources_used: "未声明引用的输入来源",
  missing_structured_levels: "未给出关键价位结构",
  is_passed_threshold_violation: "质量评分未达通过门槛",
  invalid_overall_score: "综合质量分超出有效范围",
  invalid_consistency_score: "一致性评分超出有效范围",
  invalid_data_accuracy_score: "数据准确性评分超出有效范围",
  invalid_actionability_score: "可执行性评分超出有效范围",
  unauthorized_reference: "引用了未授权的字段或数据",
  evidence_untraceable: "论据无法在输入中追溯",
};

/** 画布证据台账：读数状态 / 引用来源。未知值原样透出。 */
export const CANVAS_READOUT_STATUS_LABELS: Record<string, string> = {
  ok: "可读",
  partial: "部分可读",
  unavailable: "不可读",
};

export const CANVAS_CITATION_VIA_LABELS: Record<string, string> = {
  structured: "声明使用",
  evidence: "明确引用",
};

/** 读数不可用原因：与网关 `unavailable_reason` 同一批码；未知码原样带出。 */
const CANVAS_READOUT_REASON_LABELS: Record<string, string> = {
  anchor_outside_window: "锚点超出计算窗口",
  projection_limit_exceeded: "超出投影上限",
  non_contiguous_snapshot: "快照有缺口，无法投影",
  zero_time_span: "锚点落在同一根 K 内且时间相同",
  segment_ended: "线段已结束",
  segment_not_started: "线段尚未开始",
  outside_ray_domain: "射线在 as_of 的域外",
  outside_vwap_domain: "锚点在 as_of 之后",
  zero_volume: "区间累计成交量为 0",
  missing_ohlcv_series: "缺少量价序列",
  zero_line_price: "线价为 0",
  zero_channel_width: "通道宽度为 0",
  zero_risk: "风险距离为 0",
  zero_reward: "回报距离为 0",
  zero_leg: "谐波腿长为 0",
  zero_span: "两锚点同价",
  not_enough_anchors: "锚点数量不足",
  unreadable_anchor: "锚点不可读",
  no_basis_price: "缺少分析现价",
};

export function formatCanvasReadoutReason(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  return value ? translate(CANVAS_READOUT_REASON_LABELS[value] ?? value, language) : null;
}
