import { tWarn } from "@/ui/lib/i18n/ui-language";
import { formatClockTime, formatProgressNote } from "@/ui/lib/presentation";

import { DEGRADATION_REASON_LABELS } from "./report-provenance-labels";

export function formatEventTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--";
  return formatClockTime(date);
}

export function eventStageId(payload: Record<string, unknown> | undefined): string | undefined {
  return typeof payload?.stage_id === "string" ? payload.stage_id : undefined;
}

function eventNote(payload: Record<string, unknown> | undefined): string | undefined {
  return typeof payload?.note === "string" && payload.note ? payload.note : undefined;
}

/** 降级原因码 → 中文。未知码原样带出来，不替网关编一个原因。 */
function formatDegradationReason(reason: string): string {
  return reason
    .split(",")
    .map((code) => code.trim())
    .filter(Boolean)
    .map((code) => tWarn(DEGRADATION_REASON_LABELS[code] ?? tWarn("原因码 {code}", { code })))
    .join(" · ");
}

/** 输入降级与内容降级分开数：前者是数据没拿到，后者是输出被兜底。 */
export function formatDegradedSummary(input: number, content: number): string {
  const parts: string[] = [];
  if (input > 0) parts.push(tWarn("{count} 步输入降级", { count: input }));
  if (content > 0) parts.push(tWarn("{count} 步内容降级", { count: content }));
  return parts.length ? tWarn("其中 {parts}", { parts: parts.join(" · ") }) : "";
}

/** 补数可见化：根数账由网关随 `backfill_detail` 带来，原样渲染——
    它是账目不是枚举，不走 note 映射；没有它的回退读 note。 */
export function eventDetail(payload: Record<string, unknown> | undefined): string | undefined {
  if (typeof payload?.backfill_detail === "string" && payload.backfill_detail) {
    return payload.backfill_detail;
  }
  if (typeof payload?.reason === "string" && payload.reason) {
    return formatDegradationReason(payload.reason);
  }
  const note = eventNote(payload);
  return note === undefined ? undefined : (formatProgressNote(note) ?? undefined);
}
