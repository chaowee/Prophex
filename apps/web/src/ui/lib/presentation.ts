import { currentUiLanguage, tWarn, translate } from "./i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "./output-language";
import { TIMEFRAME_LABELS } from "./timeframe-labels";

// 与网关 `localization.py` 同一判据：含中文的字符集取宽（扩展 A 区也算），两份"是不是中文"的
// 判据若各写一份，同一条消息会一边显示原文、另一边显示兜底话。
const CHINESE_TEXT_RE = /[\u3400-\u9fff]/;

/** 标签键的统一读法：去空白、转小写；缺省与空白都压成空串（查表时自然落到兜底）。 */
function normalizeLabelKey(value: string | null | undefined): string {
  return String(value ?? "")
    .trim()
    .toLowerCase();
}

export function hasChineseText(value: string | null | undefined): boolean {
  return CHINESE_TEXT_RE.test(String(value ?? ""));
}

type DirectionLabelMap = {
  long: string;
  short: string;
  fallback: string;
};

const DIRECTION_LABELS: Record<OutputLanguage, DirectionLabelMap> = {
  "zh-CN": { long: "偏多", short: "偏空", fallback: "观察" },
  "en-US": { long: "Long", short: "Short", fallback: "Watch" },
};

function formatDirectionLikeLabel(
  direction: string | null | undefined,
  language: string | null | undefined,
  labels: Record<OutputLanguage, DirectionLabelMap>,
): string {
  const normalizedLanguage = normalizeOutputLanguage(language);
  const normalized = normalizeLabelKey(direction);
  const map = labels[normalizedLanguage];
  if (normalized === "long") return map.long;
  if (normalized === "short") return map.short;
  return map.fallback;
}

export function formatDirectionLabel(
  direction: string | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  return formatDirectionLikeLabel(direction, language, DIRECTION_LABELS);
}

export function formatReportStatusLabel(
  status: string | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  const normalizedLanguage = normalizeOutputLanguage(language);
  const normalized = normalizeLabelKey(status);
  if (normalized === "completed") return translate("已完成", normalizedLanguage);
  if (normalized === "partial") return translate("部分结果", normalizedLanguage);
  if (normalized === "cancelled") return translate("已取消", normalizedLanguage);
  if (normalized === "running") return translate("进行中", normalizedLanguage);
  if (normalized === "queued") return translate("排队中", normalizedLanguage);
  return String(status ?? "--");
}

export function formatDataQualityLabel(
  status: string | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  const normalizedLanguage = normalizeOutputLanguage(language);
  const normalized = normalizeLabelKey(status);
  if (normalized === "complete") return translate("数据完整", normalizedLanguage);
  if (normalized === "partial") return translate("部分数据", normalizedLanguage);
  if (normalized === "unavailable") return translate("数据不可用", normalizedLanguage);
  return String(status ?? "--");
}

export function formatTrendLabel(
  trend: string | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  const normalizedLanguage = normalizeOutputLanguage(language);
  const normalized = normalizeLabelKey(trend);
  if (normalized === "rising" || normalized === "up") return translate("上行", normalizedLanguage);
  if (normalized === "falling" || normalized === "down") return translate("下行", normalizedLanguage);
  if (normalized === "flat" || normalized === "neutral") return translate("持平", normalizedLanguage);
  return String(trend ?? "--");
}

export function formatTimeframeLabel(
  timeframe: string | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  const normalizedLanguage = normalizeOutputLanguage(language);
  const normalized = normalizeLabelKey(timeframe);
  if (!normalized) {
    return "--";
  }
  return TIMEFRAME_LABELS[normalizedLanguage][normalized] ?? String(timeframe);
}

export function formatTimeframeListLabel(
  timeframes: Array<string | null | undefined> | null | undefined,
  language: string | null | undefined = "zh-CN",
): string {
  const items = (timeframes ?? [])
    .map((item) => formatTimeframeLabel(item, language))
    .filter((item) => item && item !== "--");

  return items.length > 0 ? items.join(" / ") : "--";
}

/** `market_derivatives_partial` 的中文名：进度说明与报告降级原因两处共用，改一处两边同时变。 */
export const MARKET_DERIVATIVES_PARTIAL_LABEL = "衍生品数据不完整";

/**
 * 阶段进度 note 的中文映射。
 *
 * note 是**机器契约**（网关发英文常量，前端负责展示文案——与 error code 同一约定），
 * 没有映射表的话 `market_core_loading` 之类的英文常量会被原样打进「当前阶段」那一格，
 * 直接暴露给用户。这里把网关实际产出的取值补全。
 *
 * 复核发射点：`services/market_service.py` 的两处 `progress_callback`
 *（`market_core_loading` / `market_derivatives_waiting`）与
 * `services/orchestrator_workflow.py` 的 `technical_facts_*`
 *（外加上一行的 `market_snapshot_complete` / `market_derivatives_partial`）。
 *
 * 未登记的 note 原样返回，而不是编一句中文——擅自翻译会让"新增了一个没人处理的 note"
 * 这件事静默消失（先例见 `DIAGNOSTICS_CHECK_LABELS` 的注释）。
 */
const PROGRESS_NOTE_LABELS: Record<string, string> = {
  market_core_loading: "正在加载市场快照",
  market_backfill: "补取分析窗口",
  market_derivatives_waiting: "正在采集衍生品数据",
  market_snapshot_complete: "市场快照已完成",
  market_derivatives_partial: MARKET_DERIVATIVES_PARTIAL_LABEL,
  technical_facts_computing: "正在计算技术事实",
  technical_facts_complete: "技术事实已生成",
};

export function formatProgressNote(note: string | null | undefined): string | null {
  if (!note) return null;
  const normalized = String(note).trim();
  if (!normalized) return null;
  const label = PROGRESS_NOTE_LABELS[normalized] ?? normalized;
  return tWarn(label);
}

const DIAGNOSTICS_CHECK_LABELS: Record<string, string> = {
  // 这张表要与后端产出的检查 id 一一对应：漏一个，那一项就会把英文 id
  // 原样泄漏进界面（如 "migration_state：Migration status: failed"）。
  gateway_runtime: "网关运行",
  settings_integrity: "设置完整性",
  state_directory: "状态目录",
  database_storage: "数据库存储",
  log_file: "日志文件",
  migration_state: "数据库迁移",
  runtime_mode: "运行模式",
  market_live: "市场数据",
  // 与 market_live 是两个问题：那个探 REST 快照，这一格问"行情流还送不送帧"。
  upstream_stream: "上游推送",
  // 当前系统代理与已应用到连接的计划是否一致。
  market_network: "网络出口",
  deepseek_model: "DeepSeek 模型",
};

export function formatDiagnosticsCheckLabel(checkId: string, language: OutputLanguage = currentUiLanguage()): string {
  const normalized = normalizeLabelKey(checkId);
  const label = DIAGNOSTICS_CHECK_LABELS[normalized] ?? checkId;
  return translate(label, language);
}

/**
 * 诊断三态的共用读法：overall 卡与逐项检查列表说同一套词——
 * "正常/需关注/失败"只住在设置页 overall 卡的内联三元里，逐项列表要它就得抄第二份。
 */
const DIAGNOSTICS_STATUS_WORDS: Record<"ok" | "attention" | "fail", string> = {
  ok: "正常",
  attention: "需关注",
  fail: "失败",
};

export function formatDiagnosticsStatusWord(
  status: "ok" | "attention" | "fail",
  language: OutputLanguage = currentUiLanguage(),
): string {
  return translate(DIAGNOSTICS_STATUS_WORDS[status], language);
}

/**
 * 时间戳的共用读法：读不出来就说读不出来。
 *
 * 这份守门在仓里被写过三遍（`RailContent` 私有、`settings-page-utils` 导出、`DebugPanel` 内联），
 * 而第四处 `HistoryReferenceModal` 没有它——坏掉的 `updated_at` 于是在界面上印成 `Invalid Date`。
 * 收敛到这里，缺省与不可解析都给 `--`（不是"没有报告"，是"这一格没读出来"）。
 *
 * 形状固定为本地时区的 `2026-09-13 08:10:00`：`toLocaleString` 随机器 locale 走，
 * 同一份数据在两台机器上会印成两种样子。
 */
function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatTimestampOrDash(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined) return "--";
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) return "--";
  const date = `${parsed.getFullYear()}-${pad2(parsed.getMonth() + 1)}-${pad2(parsed.getDate())}`;
  const time = `${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}:${pad2(parsed.getSeconds())}`;
  return `${date} ${time}`;
}

export function formatShortTimestampOrDash(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined) return "--";
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) return "--";
  return `${pad2(parsed.getMonth() + 1)}-${pad2(parsed.getDate())} ${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}`;
}

/**
 * 钟点（时分秒）的共用读法：一律 24 小时制。
 *
 * 这个界面只有中文，跟着浏览器 locale 走就会在同一行里混进 "1:57:42 PM" 那种写法。
 * 时区**照**跟随本机——工作站就在本机跑，"最近快照 17:00" 说的就是你桌上的表。
 */
export function formatClockTime(date: Date): string {
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}

/**
 * 辩论轮次阶段的**五种 stage_id 家族**（`orchestrator/helpers.build_persona_plan` 产的就是这五种）。
 * 唯一一份：阶段标签与"折叠成单个多空辩论步骤"两处都要用它——分成两份的表现是加一种轮次阶段时
 * 一边认识、另一边不认识。
 */
export const ROUND_STAGE_FAMILIES = [
  "judge_round",
  "long_round",
  "short_round",
  "long_rebuttal_round",
  "short_rebuttal_round",
] as const;

const STAGE_ROUND_LABELS: Record<(typeof ROUND_STAGE_FAMILIES)[number], string> = {
  judge_round: "第{n}轮裁决",
  long_round: "第{n}轮多头论证",
  short_round: "第{n}轮空头论证",
  long_rebuttal_round: "第{n}轮多头反驳",
  short_rebuttal_round: "第{n}轮空头反驳",
};

const STAGE_ROUND_PATTERNS: Array<{ regex: RegExp; label: string }> = ROUND_STAGE_FAMILIES.map((family) => ({
  regex: new RegExp(`^${family}_(\\d+)$`),
  label: STAGE_ROUND_LABELS[family],
}));

const STAGE_LABELS: Record<string, string> = {
  // 值是 zh 键（词典里给英文面）；渲染时经 tWarn。
  workflow: "初始化任务",
  data_gathering: "拉取市场快照",
  technical_facts: "生成技术事实",
  history_reference: "加载历史引用",
  technical: "技术面分析",
  sentiment: "市场情绪分析",
  judge: "裁判综合",
  final_report: "终稿报告",
  finalreporter: "终稿报告",
  evaluator: "质量评估",
  position: "仓位估算",
  polling_fallback: "降级轮询",
  cancelling: "取消中",
  debate: "多空辩论",
};

/** 非精确命中的复合阶段名：按关键词顺序兜底（长反驳在论证之前）。 */
const STAGE_SUBSTRING_LABELS: Array<[string, string]> = [
  ["long_rebuttal", "多头反驳"],
  ["short_rebuttal", "空头反驳"],
  ["long_round", "多头论证"],
  ["short_round", "空头论证"],
];

export function formatStageLabel(
  stageId: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!stageId) {
    return translate("等待分配", language);
  }

  const normalized = normalizeLabelKey(stageId);
  for (const { regex, label } of STAGE_ROUND_PATTERNS) {
    const match = normalized.match(regex);
    if (match) return translate(label, language, { n: match[1] ?? "" });
  }

  const exact = STAGE_LABELS[normalized];
  if (exact) return translate(exact, language);
  const substring = STAGE_SUBSTRING_LABELS.find(([needle]) => normalized.includes(needle));
  if (substring) return translate(substring[1], language);

  return String(stageId);
}

const SIGNAL_CATEGORY_LABELS: Record<string, string> = {
  trend: "趋势",
  momentum: "动量",
  structure: "结构",
  volume: "量能",
  sentiment: "情绪",
};

export function formatSignalCategory(
  category: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  const normalized = normalizeLabelKey(category);
  const label = SIGNAL_CATEGORY_LABELS[normalized] ?? (normalized || "--");
  return translate(label, language);
}

const SIGNAL_INDICATOR_LABELS: Record<string, string> = {
  ema_stack: "均线排列",
  price_vs_ema200: "价格 vs EMA200",
  vwap: "VWAP",
  boll: "布林带",
  kc: "肯特纳通道",
  supertrend: "超级趋势",
  ichimoku: "一目均衡表",
  sar: "抛物线转向",
  trend_bias: "趋势偏置",
  macd: "MACD",
  adx: "ADX",
  rsi: "RSI",
  stoch_rsi: "StochRSI",
  mfi: "MFI",
  kdj: "KDJ",
  cci: "CCI",
  structure_state: "结构状态",
  range_position: "区间位置",
  intrabar_regime_shock: "盘中异动警示",
  cvd: "CVD",
  obv: "OBV",
  volume_confirmation: "量能确认",
  funding_rate: "资金费率",
  // 5m 不在当前产出清单里，标签**保留**：旧报告的 signal_events 仍可能带这个
  // id，而 `gate:contract` 的对账是单向的（网关产出的必须有标签；历史 id 允许只在这边）。
  taker_buy_sell_ratio: "主动买卖比",
  taker_buy_sell_ratio_1h: "主动买卖比(1h)",
  long_short_ratio: "多空比",
  coin_oi_regime: "币本位持仓象限",
  spot_perp_flow: "期现主动流",
  sentiment_direction: "情绪方向",
};

export function formatSignalIndicator(
  indicator: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  const normalized = normalizeLabelKey(indicator);
  const label = SIGNAL_INDICATOR_LABELS[normalized] ?? (normalized || "--");
  return translate(label, language);
}

export function formatSignalStrength(
  strength: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  // null = 这一维没有评估（网关侧同一个状态念「未评估」，与报告里方向那一格同词）。
  if (strength === null || strength === undefined) return translate("未评估", language);
  const normalized = normalizeLabelKey(strength);
  if (normalized === "strong") return translate("强", language);
  if (normalized === "moderate") return translate("中", language);
  if (normalized === "weak") return translate("弱", language);
  return normalized || "--";
}

export function formatSignalDirectionLabel(
  direction: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  const normalized = normalizeLabelKey(direction);
  if (normalized === "bullish" || normalized === "long") return translate("多", language);
  if (normalized === "bearish" || normalized === "short") return translate("空", language);
  return translate("中性", language);
}

const PERSONA_LABELS: Record<string, string> = {
  Technical: "技术面",
  Sentiment: "情绪面",
  Long: "多头",
  Short: "空头",
  Judge: "裁决",
  FinalReporter: "终稿报告",
  Evaluator: "质量评估",
};

export function formatPersonaLabel(
  persona: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  const normalized = String(persona ?? "").trim();
  const label = PERSONA_LABELS[normalized] ?? (normalized || "--");
  return translate(label, language);
}

/**
 * 运行事件 `event_type` 的中文映射，与 `PROGRESS_NOTE_LABELS` 是同一套机器契约：
 * 网关发英文常量，前端负责展示文案。发射点在 `services/task_lifecycle.py` /
 * `services/orchestrator_workflow.py` / `services/orchestrator_personas.py` /
 * `services/market_service.py`，另有 `services/task_service.py`（`workflow_cancelling` /
 * `workflow_restarted`）、`services/orchestrator_finalizer.py`（`workflow_timeout`）
 * 与 `services/task_state.py`（`workflow_failed`）。网关新增取值必须在这里登记，
 * 否则英文常量会直接进运行时间线。
 *
 * 未登记的 event_type 原样返回，不编造翻译。
 */
const EVENT_ACTION_LABELS: Record<string, string> = {
  stage_started: "开始",
  stage_completed: "完成",
  stage_degraded: "降级",
  stage_progress: "进度",
  workflow_started: "启动",
  workflow_timeout: "超时",
  workflow_restarted: "重试",
  stage_failed: "阶段失败",
  debate_round_completed: "辩论轮次完成",
  report_updated: "报告已更新",
  workflow_completed: "工作流完成",
  workflow_failed: "工作流失败",
  workflow_cancelled: "已取消",
  workflow_cancelling: "正在取消",
  market_connection_lost: "行情连接中断",
  market_connection_restored: "行情连接恢复",
};

export function formatEventAction(eventType: string | null | undefined): string {
  const normalized = normalizeLabelKey(eventType);
  const label = EVENT_ACTION_LABELS[normalized] ?? (normalized || "--");
  return tWarn(label);
}
