/**
 * 报告事后复盘与方案实盘路径核验词表（对应网关 `ReportPlanOutcome` 的状态与结果说明码）。
 * 未知码原样显示，不替网关编造标签。
 */

import type { OutputLanguage, ReportOutcomeStatus } from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";

const REPORT_OUTCOME_STATUS_LABELS: Record<ReportOutcomeStatus, string> = {
  not_applicable: "无可执行方案",
  no_post_data: "暂无后续 K 线",
  data_gap: "本地 K 线断档",
  awaiting_entry: "待触及入场区",
  entered_open: "已入场·持仓观察中",
  tp1_hit: "已达 TP1",
  tp2_hit: "已达 TP2",
  target_hit: "目标全额达成",
  invalidated: "已触及失效/止损",
  missed: "未入场直达目标",
  ambiguous_intrabar: "同根先后不可判",
};

const REPORT_OUTCOME_NOTE_LABELS: Record<string, string> = {
  no_selected_plan: "本报告未选定多空执行方案。",
  watch_only_plan: "选定方案为仅观察，不计入实盘路径核验。",
  insufficient_plan_levels: "方案缺少完整入场或止损价位。",
  unsupported_timeframe: "管理周期不支持本地回放。",
  no_closed_bars_after_report: "报告生成后本地尚无已收盘的管理周期 K 线。",
  post_report_kline_gap: "报告生成后本地已收盘 K 线存在时间断档，补齐行情前无法诚实核验完整路径。",
  stop_loss_hit: "入场后触及止损失效位。",
  pre_entry_invalidation: "尚未触及入场区即先跌破/涨破失效位，前提破坏。",
  missed_entry_to_tp1: "价格未回踩入场区即直达第一止盈位。",
  intrabar_entry_and_stop: "单根 K 线同时覆盖入场区与止损位且开盘居中，K 线粒度无法诚实判定先后。",
  intrabar_entry_and_target: "单根 K 线同时覆盖入场区与第一止盈位且开盘居间，K 线粒度无法判定先踏空还是先成交。",
  intrabar_stop_and_target: "入场后单根 K 线同时穿刺止损与未达成目标，K 线粒度无法诚实判定先后。",
  intrabar_stop_after_partial_tp: "达成前序分批止盈后，后续单根同时触及止损与更远目标。",
  stopped_after_tp1: "达成 TP1 后回撤触及原止损位。",
  stopped_after_tp2: "达成 TP2 后回撤触及原止损位。",
};

export function formatReportOutcomeStatus(
  status: ReportOutcomeStatus,
  language: OutputLanguage = currentUiLanguage(),
): string {
  return translate(REPORT_OUTCOME_STATUS_LABELS[status] ?? status, language);
}

export function formatReportOutcomeNote(
  noteCode: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!noteCode) return null;
  return translate(REPORT_OUTCOME_NOTE_LABELS[noteCode] ?? noteCode, language);
}
