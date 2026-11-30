import { tWarn } from "@/ui/lib/i18n/ui-language";
import type { DiagnosticsSummaryResponse } from "@/ui/pages/settings/settings-client";
import {
  diagnosticsModelCheck,
  modelRuntimeStateFromCheck,
  type ModelRuntimeState,
} from "@/ui/pages/settings/settings-page-utils";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

const DEFAULT_PROVIDER_RUNTIME_LABEL = "模型待配置";
/** 首次拿到诊断数据之前的占位：不冒充结论（"待配置"只是初值，不代表已探测）。 */
export const PENDING_PROVIDER_RUNTIME_LABEL = "模型检测中";
/** 网关不可达时模型状态无从得知，此时不该声称"待配置"。 */
export const UNKNOWN_PROVIDER_RUNTIME_LABEL = "模型状态未知";
/** 探测过且失败——与"没配密钥"是两件事，处置也不同（后者去设置页，前者看诊断原文）。 */
const FAILED_PROVIDER_RUNTIME_LABEL = "模型连接失败";

/**
 * 侧栏的措辞表：状态由 `settings-page-utils.modelRuntimeStateFromCheck` 判定，这里只负责怎么说。
 * 五档一一对齐，缺档就编译不过——"新增一种状态却忘了给侧栏措辞"不能靠运行时兜。
 */
const PROVIDER_RUNTIME_LABEL_BY_STATE: Record<ModelRuntimeState, string> = {
  connected: "DeepSeek 可用",
  probing: PENDING_PROVIDER_RUNTIME_LABEL,
  unconfigured: DEFAULT_PROVIDER_RUNTIME_LABEL,
  failed: FAILED_PROVIDER_RUNTIME_LABEL,
  unknown: UNKNOWN_PROVIDER_RUNTIME_LABEL,
};

function formatConclusionTime(value: string | null): string {
  if (!value) return "--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

function buildSidebarSummary(item: MarketSymbolsResponseItem) {
  if (item.analysis_status === "running") return tWarn("分析中");
  if (item.analysis_status !== "ready") return null;
  const updatedAt = formatConclusionTime(item.last_conclusion_at);
  // 方向**不上自选列表**：同一交易对的方向随分析周期变化（4h 多、1d 空都可能），
  // 一个没有周期的裸方向会被读成对这个交易对的单向结论。方向留给报告页。
  return updatedAt === "--" ? tWarn("已有报告") : tWarn("已有报告 · {time}", { time: updatedAt });
}

function findDiagnosticCheck(summary: DiagnosticsSummaryResponse | null, checkId: string) {
  return summary?.checks.find((check) => check.check_id === checkId) ?? null;
}

function buildModelRuntimeLabel(summary: DiagnosticsSummaryResponse | null): string {
  return PROVIDER_RUNTIME_LABEL_BY_STATE[modelRuntimeStateFromCheck(diagnosticsModelCheck(summary))];
}

/**
 * 告警槽是**没有专属出口的检查**的兜底：deepseek_model 有常驻专属出口
 * （侧栏模型标签 + 设置页胶囊），再进告警就是同一事实第二处播报。多条 fail 时按
 * 服务端数组序播第一条，其余经 overall_status 与检查项计数可见。
 */
function isCriticalAlertCandidate(check: DiagnosticsSummaryResponse["checks"][number]): boolean {
  return check.status === "fail" && check.check_id !== "deepseek_model";
}

function buildCriticalAlert(summary: DiagnosticsSummaryResponse | null): { kind: string; detail: string } | null {
  if (!summary) return null;
  const candidate = summary.checks.find(isCriticalAlertCandidate);
  if (!candidate) return null;
  const detail = candidate.detail?.trim();
  // 原因没读到就整条不播，别用半句话冒充结论。
  if (!detail) return null;
  return { kind: candidate.check_id, detail };
}

function isMarketSourceFailure(summary: DiagnosticsSummaryResponse | null): boolean {
  const marketLive = summary?.checks.find((check) => check.check_id === "market_live");
  return marketLive?.status === "fail";
}

function resolveSelectedSymbol(items: MarketSymbolsResponseItem[], preferredSymbol?: string) {
  return preferredSymbol && items.some((item) => item.symbol === preferredSymbol)
    ? preferredSymbol
    : (items[0]?.symbol ?? "");
}

/** 删除当前 symbol 时，整页报告必须跟着关：它的页头读的是当前选中项。 */
function shouldCloseReportOnSymbolRemoval(
  openReportId: string | null,
  selectedSymbolId: string,
  removedSymbol: string,
): boolean {
  return openReportId !== null && removedSymbol === selectedSymbolId;
}

export {
  buildSidebarSummary,
  findDiagnosticCheck,
  buildModelRuntimeLabel,
  buildCriticalAlert,
  isMarketSourceFailure,
  resolveSelectedSymbol,
  shouldCloseReportOnSymbolRemoval,
};
