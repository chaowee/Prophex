import type {
  AnalogPresetId,
  OutputLanguage,
  ResearchLensId,
  ResearchRunStatus,
  ResearchSyncJobKind,
  ResearchSyncJobStatus,
} from "@/generated/gateway-contracts";
import { extractGatewayConflictId, fetchGatewayJson } from "@/ui/lib/gateway-client";
import { buildQuery } from "@/ui/lib/query-utils";

import type {
  ResearchCockpitResponse,
  ResearchContextBundleResponse,
  ResearchDocument,
  ResearchDocumentSummaryItem,
  ResearchRunStatusResponse,
  ResearchSyncJob,
  StrategicAnchorCard,
  StrategicAnchorUpdateRequest,
} from "@/generated/gateway-response-contracts";

function buildResearchQuery(params: {
  symbol?: string | null;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
}): string {
  const qs = new URLSearchParams();
  if (params.symbol) qs.set("symbol", params.symbol);
  if (params.analog_preset) qs.set("analog_preset", params.analog_preset);
  if (typeof params.lookback_days === "number") qs.set("lookback_days", String(params.lookback_days));
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export async function loadResearchCockpit(
  params: {
    symbol: string;
    analog_preset?: AnalogPresetId;
    lookback_days?: number;
  },
  options?: { signal?: AbortSignal },
): Promise<ResearchCockpitResponse> {
  const res = await fetchGatewayJson<{ data: ResearchCockpitResponse }>(
    `/api/v1/research/cockpit${buildResearchQuery(params)}`,
    { signal: options?.signal },
  );
  return res.data;
}

export async function loadResearchContextBundle(params: {
  symbol?: string | null;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
}): Promise<ResearchContextBundleResponse> {
  const res = await fetchGatewayJson<{ data: ResearchContextBundleResponse }>(
    `/api/v1/research/context-bundle${buildResearchQuery(params)}`,
  );
  return res.data;
}

export async function importExternalResearch(payload: Record<string, unknown>): Promise<ResearchDocument> {
  const res = await fetchGatewayJson<{ data: ResearchDocument }>("/api/v1/research/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.data;
}

export function isResearchSyncJobTerminal(status: ResearchSyncJobStatus): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}

export function researchSyncConflictJobId(error: unknown): string | null {
  return extractGatewayConflictId(error, "job_id");
}

export async function startResearchSyncJob(payload: {
  kind: ResearchSyncJobKind;
  symbol?: string | null;
  force?: boolean;
}): Promise<ResearchSyncJob> {
  const res = await fetchGatewayJson<{ data: ResearchSyncJob }>("/api/v1/research/sync-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function getActiveResearchSyncJob(options?: { signal?: AbortSignal }): Promise<ResearchSyncJob | null> {
  const res = await fetchGatewayJson<{ data: ResearchSyncJob | null }>("/api/v1/research/sync-jobs/active", {
    signal: options?.signal,
  });
  return res.data;
}

export async function getResearchSyncJob(jobId: string, options?: { signal?: AbortSignal }): Promise<ResearchSyncJob> {
  const res = await fetchGatewayJson<{ data: ResearchSyncJob }>(
    `/api/v1/research/sync-jobs/${encodeURIComponent(jobId)}`,
    { signal: options?.signal },
  );
  return res.data;
}

export async function cancelResearchSyncJob(jobId: string): Promise<ResearchSyncJob> {
  const res = await fetchGatewayJson<{ data: ResearchSyncJob }>(
    `/api/v1/research/sync-jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST" },
  );
  return res.data;
}

export async function listResearchDocuments(symbol?: string): Promise<ResearchDocumentSummaryItem[]> {
  const res = await fetchGatewayJson<{ items: ResearchDocumentSummaryItem[]; total: number }>(
    `/api/v1/research/documents${buildQuery({ symbol, limit: 40 })}`,
  );
  return res.items;
}

export async function loadResearchDocument(researchId: string): Promise<ResearchDocument> {
  const res = await fetchGatewayJson<{ data: ResearchDocument }>(
    `/api/v1/research/documents/${encodeURIComponent(researchId)}`,
  );
  return res.data;
}

export async function deleteResearchDocument(researchId: string): Promise<void> {
  await fetchGatewayJson<{ data: { research_id: string; deleted: boolean } }>(
    `/api/v1/research/documents/${encodeURIComponent(researchId)}`,
    { method: "DELETE" },
  );
}

export function isResearchRunTerminal(status: ResearchRunStatus): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}

export function researchRunConflictRunId(error: unknown): string | null {
  return extractGatewayConflictId(error, "run_id");
}

export async function startResearchRun(payload: {
  lens: ResearchLensId;
  symbol?: string | null;
  question?: string | null;
  reference_report_id?: string | null;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
  web_enabled?: boolean;
  output_language?: OutputLanguage;
}): Promise<ResearchRunStatusResponse> {
  const res = await fetchGatewayJson<{ data: ResearchRunStatusResponse }>("/api/v1/research/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function getActiveResearchRun(options?: {
  signal?: AbortSignal;
}): Promise<ResearchRunStatusResponse | null> {
  const res = await fetchGatewayJson<{ data: ResearchRunStatusResponse | null }>("/api/v1/research/runs/active", {
    signal: options?.signal,
  });
  return res.data;
}

export async function pollResearchRun(runId: string, signal?: AbortSignal): Promise<ResearchRunStatusResponse> {
  const res = await fetchGatewayJson<{ data: ResearchRunStatusResponse }>(
    `/api/v1/research/runs/${encodeURIComponent(runId)}`,
    signal ? { signal } : undefined,
  );
  return res.data;
}

export async function cancelResearchRun(runId: string): Promise<ResearchRunStatusResponse> {
  const res = await fetchGatewayJson<{ data: ResearchRunStatusResponse }>(
    `/api/v1/research/runs/${encodeURIComponent(runId)}/cancel`,
    { method: "POST" },
  );
  return res.data;
}

export async function listActiveStrategicAnchors(symbol?: string): Promise<StrategicAnchorCard[]> {
  const res = await fetchGatewayJson<{ items: StrategicAnchorCard[]; total: number }>(
    `/api/v1/research/anchors/active${buildQuery({ symbol })}`,
  );
  return res.items;
}

export async function updateStrategicAnchor(
  anchorId: string,
  patch: Partial<StrategicAnchorUpdateRequest>,
): Promise<StrategicAnchorCard> {
  const res = await fetchGatewayJson<{ data: StrategicAnchorCard }>(
    `/api/v1/research/anchors/${encodeURIComponent(anchorId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    },
  );
  return res.data;
}
