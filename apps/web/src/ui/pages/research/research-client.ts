import type {
  AnalogPresetId,
  OutputLanguage,
  ResearchLensId,
  ResearchUpstreamSource,
} from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { buildQuery } from "@/ui/lib/query-utils";

import type {
  DailyHistoryFillResponse,
  MacroSyncResponse,
  ResearchCockpitResponse,
  ResearchContextBundleResponse,
  ResearchDocument,
  ResearchDocumentSummaryItem,
  ResearchRunStatusResponse,
  StrategicAnchorCard,
  StrategicZoneBand,
} from "./research-types";

function buildResearchQuery(params: {
  symbol?: string | null;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
  include_breadth?: boolean;
}): string {
  const qs = new URLSearchParams();
  if (params.symbol) qs.set("symbol", params.symbol);
  if (params.analog_preset) qs.set("analog_preset", params.analog_preset);
  if (typeof params.lookback_days === "number") qs.set("lookback_days", String(params.lookback_days));
  if (typeof params.include_breadth === "boolean") qs.set("include_breadth", String(params.include_breadth));
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export async function loadResearchCockpit(params: {
  symbol: string;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
  include_breadth?: boolean;
}): Promise<ResearchCockpitResponse> {
  const res = await fetchGatewayJson<{ data: ResearchCockpitResponse }>(
    `/api/v1/research/cockpit${buildResearchQuery(params)}`,
  );
  return res.data;
}

export async function loadResearchContextBundle(params: {
  symbol?: string | null;
  analog_preset?: AnalogPresetId;
  lookback_days?: number;
  include_breadth?: boolean;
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

export async function syncResearchMacro(
  symbol: string,
  payload: { sources?: ResearchUpstreamSource[]; force?: boolean } = {},
): Promise<MacroSyncResponse> {
  const res = await fetchGatewayJson<{ data: MacroSyncResponse }>(
    `/api/v1/research/macro/sync${buildQuery({ symbol })}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  return res.data;
}

export async function fillResearchDailyHistory(symbol: string): Promise<DailyHistoryFillResponse> {
  const res = await fetchGatewayJson<{ data: DailyHistoryFillResponse }>("/api/v1/research/daily-history/fill", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol }),
  });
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

export async function pollResearchRun(runId: string): Promise<ResearchRunStatusResponse> {
  const res = await fetchGatewayJson<{ data: ResearchRunStatusResponse }>(
    `/api/v1/research/runs/${encodeURIComponent(runId)}`,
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
  patch: Partial<{
    title: string;
    strategic_bias: "bullish" | "bearish" | "neutral";
    thesis: string;
    key_zones: StrategicZoneBand[];
    invalidation_price: string | null;
    invalidation_direction: "below" | "above" | null;
    invalidation_macro_rule: string | null;
    invalidation_summary: string;
    expires_at: string | null;
    is_active: boolean;
  }>,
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
