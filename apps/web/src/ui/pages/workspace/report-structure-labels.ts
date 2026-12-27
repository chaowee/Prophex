/**
 * 方案结构扣分理由解析、筹码分布读数格式化与裁决方案名转换。
 *
 * 独立于 `report-quality-labels.ts`，使单文件保持在行数预算之内，并供报告数据栏与 Markdown 导出共用。
 */
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { currentUiLanguage, joinList, translate } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import { formatDirectionLabel, formatStageLabel, formatTimeframeLabel } from "@/ui/lib/presentation";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { ExecutionPlans } from "@/generated/gateway-response-contracts";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { formatPlanGrade, formatPlanSetup, formatWatchReason } from "./report-quality-labels";

const DOWNGRADE_PATTERN = /Structure downgrade ([A-C])->([A-C]):\s*(.+?)\.?\s*$/;
const CAUTION_PATTERN = /Structure caution ([A-C]):\s*(.+?)\.?\s*$/;
const STOP_DISTANCE_PATTERN = /^plan\.structure\.stop_distance:(too_tight|too_wide):([\d.]+)atr$/;
const TARGET_BAND_PATTERN =
  /^plan\.structure\.target_inside_(resistance|support)_band:([\d.]+)\(([\d.]+)\.\.([\d.]+)\)$/;
const TARGET_POC_PATTERN = /^plan\.structure\.target_crosses_poc:([\d.]+)$/;
const DIVERGENCE_OPPOSITION_PATTERN =
  /^technical\.divergence_opposes_plan_direction:(bearish_regular|bullish_regular|bearish_hidden|bullish_hidden)\/([^/]+)\/([^@]+)@(\d+)bars/;
const PLAN_ID_FALLBACK_PATTERN =
  /^(long|short)_(range_reversion|trend_continuation|breakout_retest|failure_reversal|canvas_level)/;

function formatDivergenceIndicator(raw: string, language: OutputLanguage): string {
  const compact = raw.trim().replace(/\s+/g, "");
  const match = /^([A-Za-z0-9_]+)(?:\(([^)]*)\))?$/.exec(compact);
  const base = (match?.[1] ?? compact).toLowerCase();
  const params = match?.[2] ? `(${match[2]})` : "";
  const localized = normalizeOutputLanguage(language);
  const labelMap: Record<string, string> = {
    macd_histogram: translate("MACD 柱", localized),
    macd_dif: translate("MACD 快线", localized),
    stoch_rsi: "StochRSI",
    stoch_rsi_k: "StochRSI",
    stoch_rsi_d: "StochRSI",
    kdj_k: "KDJ",
    kdj_d: "KDJ",
    kdj_j: "KDJ",
  };
  const label = labelMap[base] ?? base.toUpperCase();
  return `${label}${params}`;
}

function splitDowngradeTokens(rawList: string): string[] {
  return (rawList.match(/(?:[^,(]|\([^)]*\))+/g) ?? []).map((part) => part.trim()).filter(Boolean);
}

function formatDowngradeReasonToken(token: string, language: OutputLanguage): string {
  const trimmed = token.trim();
  const stopMatch = STOP_DISTANCE_PATTERN.exec(trimmed);
  if (stopMatch) {
    const [, side, mult] = stopMatch;
    return side === "too_tight"
      ? translate("止损距离过窄（{mult} ATR，易受噪点扫损）", language, { mult: mult ?? "" })
      : translate("止损距离偏宽（{mult} ATR，结构失效点偏远）", language, { mult: mult ?? "" });
  }

  const bandMatch = TARGET_BAND_PATTERN.exec(trimmed);
  if (bandMatch) {
    const [, side, target, low, high] = bandMatch;
    const formattedTarget = formatReportNumber(target ?? "");
    const formattedRange = formatReportRange(`${low ?? ""} - ${high ?? ""}`);
    return side === "resistance"
      ? translate("目标 {target} 落入阻力带内部（{range}）", language, {
          target: formattedTarget,
          range: formattedRange,
        })
      : translate("目标 {target} 落入支撑带内部（{range}）", language, {
          target: formattedTarget,
          range: formattedRange,
        });
  }

  const pocMatch = TARGET_POC_PATTERN.exec(trimmed);
  if (pocMatch) {
    return translate("第一目标需穿越突出筹码峰 {poc}", language, {
      poc: formatReportNumber(pocMatch[1] ?? ""),
    });
  }

  const divMatch = DIVERGENCE_OPPOSITION_PATTERN.exec(trimmed);
  if (divMatch) {
    const [, kind, indicator, , bars] = divMatch;
    const kindLabel = translate(
      kind === "bearish_regular"
        ? "看跌常规背离"
        : kind === "bullish_regular"
          ? "看涨常规背离"
          : kind === "bearish_hidden"
            ? "看跌顺势隐性背离"
            : "看涨顺势隐性背离",
      language,
    );
    return translate(
      "近期存在反向{kind}（{indicator}，{bars} 根前）",
      language,
      {
        kind: kindLabel,
        indicator: formatDivergenceIndicator(indicator ?? "", language),
        bars: bars ?? "",
      },
      bars === "1" ? "report.divergence_opposes.one" : undefined,
    );
  }

  return trimmed;
}

export function formatPlanStructureDowngrade(
  rationale: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!rationale) return null;
  const cautionMatch = CAUTION_PATTERN.exec(rationale);
  if (cautionMatch) {
    const [, grade, rawList] = cautionMatch;
    if (!grade || !rawList) return null;
    const reasons = splitDowngradeTokens(rawList).map((part) => formatDowngradeReasonToken(part, language));
    if (reasons.length === 0) return null;
    return translate("结构风险提示（维持 {grade}）：{reasons}", language, {
      grade: formatPlanGrade(grade, language),
      reasons: joinList(language, reasons),
    });
  }
  const match = DOWNGRADE_PATTERN.exec(rationale);
  if (!match) return null;
  const [, fromGrade, toGrade, rawList] = match;
  if (!fromGrade || !toGrade || !rawList) return null;
  const reasons = splitDowngradeTokens(rawList).map((part) => formatDowngradeReasonToken(part, language));
  if (reasons.length === 0) return null;
  return translate("结构扣分（{from} → {to}）：{reasons}", language, {
    from: formatPlanGrade(fromGrade, language),
    to: formatPlanGrade(toGrade, language),
    reasons: joinList(language, reasons),
  });
}

export function volumeProfileRows(
  segment: ReportRecordResponse["segment_context"],
  language: OutputLanguage = currentUiLanguage(),
): Array<{ label: string; value: string }> {
  if (!segment) return [];
  const rows: Array<{ label: string; value: string }> = [];
  if (segment.poc_wall_price) {
    rows.push({
      label: translate("突出筹码峰", language),
      value: formatReportNumber(segment.poc_wall_price),
    });
  }
  if (segment.val_price && segment.vah_price) {
    rows.push({
      label: translate("价值区间", language),
      value: formatReportRange(`${segment.val_price} - ${segment.vah_price}`),
    });
  }
  if (segment.high_volume_zones?.length) {
    const multi = segment.high_volume_zones.length > 1;
    segment.high_volume_zones.forEach((zone, idx) => {
      rows.push({
        label: multi
          ? translate("高量筹码簇 {index}", language, { index: idx + 1 })
          : translate("高量筹码簇", language),
        value:
          zone.share_pct != null
            ? translate("{range}（占比 {pct}%）", language, {
                range: formatReportRange(zone.range),
                pct: zone.share_pct.toFixed(1),
              })
            : formatReportRange(zone.range),
      });
    });
  }
  if (segment.low_volume_zones?.length) {
    const multi = segment.low_volume_zones.length > 1;
    segment.low_volume_zones.forEach((zone, idx) => {
      rows.push({
        label: multi
          ? translate("流动性真空带 {index}", language, { index: idx + 1 })
          : translate("流动性真空带", language),
        value:
          zone.density_ratio != null
            ? translate("{range}（密度 {ratio}）", language, {
                range: formatReportRange(zone.range),
                ratio: zone.density_ratio.toFixed(2),
              })
            : formatReportRange(zone.range),
      });
    });
  }
  return rows;
}

export function formatJudgeSelectedPlanLabel(
  selectedPlanId: string | null | undefined,
  plans: ExecutionPlans | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!selectedPlanId) return null;
  if (plans) {
    const pool = [...(plans.candidates ?? []), plans.long_plan, plans.short_plan].filter(
      (item): item is NonNullable<typeof item> => Boolean(item),
    );
    const matched = pool.find((item) => item.plan_id === selectedPlanId);
    if (matched) {
      const setup = formatPlanSetup(matched.setup, language);
      return setup
        ? `${formatDirectionLabel(matched.direction, language)} · ${setup}`
        : formatDirectionLabel(matched.direction, language);
    }
  }
  const fallback = PLAN_ID_FALLBACK_PATTERN.exec(selectedPlanId);
  if (fallback) {
    const [, direction, setupKey] = fallback;
    const setup = formatPlanSetup(setupKey, language);
    return setup
      ? `${formatDirectionLabel(direction ?? "", language)} · ${setup}`
      : formatDirectionLabel(direction ?? "", language);
  }
  return selectedPlanId;
}

/** 空间价位尺附加提示本地化：将箱体窗口缩写 `20B`、周期码与系统结构标签转为当前界面语言。 */
export function formatPriceLadderHint(
  hint: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  const trimmed = hint?.trim();
  if (!trimmed) return null;
  if (trimmed === "系统结构" || trimmed === "System structure") {
    return translate("系统结构", language);
  }
  const boxMatch = /^(\d+)B$/i.exec(trimmed);
  if (boxMatch?.[1]) {
    return translate("{count} 根窗口", language, { count: Number.parseInt(boxMatch[1], 10) });
  }
  if (/^\d+[mhdwM]$/.test(trimmed)) {
    return formatTimeframeLabel(trimmed, language);
  }
  const isEnglish = normalizeOutputLanguage(language) === "en-US";
  return trimmed.replace(/\b(MACD_HISTOGRAM|MACD_DIF)\b/gi, (token) =>
    token.toLowerCase() === "macd_histogram"
      ? isEnglish
        ? "MACD histogram"
        : "MACD 柱体"
      : isEnglish
        ? "MACD DIF"
        : "MACD 快线",
  );
}

const MISSING_SOURCE_LABELS: Record<string, string> = {
  funding: "资金费率",
  funding_rate: "资金费率",
  oi_stats: "持仓量",
  oi_stats_1h: "持仓量(1h)",
  oi_stats_4h: "持仓量(4h)",
  open_interest: "持仓量",
  price_klines_5m: "5m 价格 K 线",
  price_klines_1h: "1h 价格 K 线",
  price_klines_4h: "4h 价格 K 线",
  global_ratio: "全局多空比",
  global_long_short_ratio: "全局多空比",
  top_position_ratio: "大户持仓比",
  top_trader_position_ratio: "大户持仓比",
  top_account_ratio: "大户账户比",
  top_trader_account_ratio: "大户账户比",
  taker_ratio: "主动买卖比(5m)",
  taker_ratio_1h: "主动买卖比(1h)",
  taker_buy_sell_ratio: "主动买卖比(5m)",
  premium: "溢价指数",
  premium_klines: "溢价 K 线",
  candles: "K 线数据",
  volume_profile: "筹码分布",
  trade_activity: "成交活跃度",
};

/** 已知后端数据缺口键转为界面语言标签，未登记键原样透出。 */
export function formatMissingSourceLabel(source: string, language: OutputLanguage = currentUiLanguage()): string {
  const mapped = MISSING_SOURCE_LABELS[source];
  return mapped ? translate(mapped, language) : source;
}

/** 置信度跨语种归一化：将中/英“未评估”哨兵按目标语言显示，百分比原样保留。 */
export function formatReportConfidence(value: string, language: OutputLanguage = currentUiLanguage()): string {
  const trimmed = value.trim();
  if (trimmed === "未评估" || trimmed === "Not assessed") {
    return translate("未评估", language);
  }
  return value;
}

/** 赔率内联标签：英文面统一使用 `R/R`，中文面保持 `RR`。 */
export function formatRrTag(rr: string, language: OutputLanguage = currentUiLanguage()): string {
  return normalizeOutputLanguage(language) === "en-US" ? `R/R ${rr}` : `RR ${rr}`;
}

const POSITION_WATCH_REASON_LABELS: Record<string, string> = {
  "no directional bias": "本次结论无方向偏向，不生成建议仓位。",
  "stop/target on the wrong side of entry": "止损或目标位于入场价错误一侧，不生成建议仓位。",
  "position size rounds down to zero": "按风险上限折算的数量不足最小精度，不生成建议仓位。",
};

export function formatPositionWatchReason(reason: string, language: OutputLanguage = currentUiLanguage()): string {
  const mapped = POSITION_WATCH_REASON_LABELS[reason];
  if (mapped) return translate(mapped, language);
  return formatWatchReason(reason, language);
}

/** 降级阶段提示：由报告正文的 Hero 底栏调用，避免与组件导出混用。 */
export function formatDegradedStagesNotice(
  report: ReportRecordResponse,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  const stages = report.degraded_stages ?? [];
  if (stages.length === 0) return null;
  const labels = stages.map((stage) => formatStageLabel(stage, language));
  return translate(
    "本次有 {count} 个内容阶段降级（{stages}）：它们的内容是降级结果，结论可信度请按此打折。",
    language,
    {
      count: stages.length,
      stages: joinList(language, labels),
    },
    stages.length === 1 ? "report.degraded_stages.one" : undefined,
  );
}
