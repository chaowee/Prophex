import type {
  AnalysisReport,
  ReportListItem,
  ReportPlanOutcomeResponse,
  ReportUserDecisionResponse,
} from "@/generated/gateway-response-contracts";
import type { ReportUserDecisionStatus } from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { buildQuery } from "@/ui/lib/query-utils";

export type ReportRecordResponse = AnalysisReport & Partial<ReportListItem>;

interface ReportListOptions {
  limit?: number;
  offset?: number;
  symbol?: string;
}

/**
 * 报告列表一页：`items` 之外还带**真总数**（网关的 `total` 与列表同源：只数解得出来的行）。
 * 分页靠 `offset` + 这个总数；调用方据此说"已载入 N 份（共 M 份）"，而不是拿已载入数冒充总数。
 */
export interface ReportListPage {
  items: ReportRecordResponse[];
  total: number;
}

export async function loadReports(options: ReportListOptions = {}): Promise<ReportListPage> {
  const response = await fetchGatewayJson<{ items: ReportRecordResponse[]; total: number }>(
    `/api/v1/reports${buildQuery(options)}`,
  );
  return { items: response.items, total: response.total };
}

export async function loadReportDetail(
  reportId: string,
  options: { signal?: AbortSignal } = {},
): Promise<ReportRecordResponse> {
  const response = await fetchGatewayJson<{ data: ReportRecordResponse }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    options,
  );
  return response.data;
}

export async function loadReportOutcome(
  reportId: string,
  options: { signal?: AbortSignal } = {},
): Promise<ReportPlanOutcomeResponse> {
  const response = await fetchGatewayJson<{ data: ReportPlanOutcomeResponse }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/outcome`,
    options,
  );
  return response.data;
}

export async function deleteReport(reportId: string): Promise<void> {
  await fetchGatewayJson<{ data: { report_id: string; deleted: boolean } }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    { method: "DELETE" },
  );
}

export async function upsertReportDecision(
  reportId: string,
  payload: { status: ReportUserDecisionStatus; note?: string | null },
): Promise<ReportUserDecisionResponse> {
  const response = await fetchGatewayJson<{ data: ReportUserDecisionResponse }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/decision`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return response.data;
}

export async function deleteReportDecision(reportId: string): Promise<void> {
  await fetchGatewayJson<{ data: { report_id: string; deleted: boolean } }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/decision`,
    { method: "DELETE" },
  );
}
