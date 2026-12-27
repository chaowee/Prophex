import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ChartToolPreference } from "@/ui/domains/workspace/chart-panel";

export async function loadChartPreferences(): Promise<ChartToolPreference[]> {
  return (await fetchGatewayJson<{ items: ChartToolPreference[] }>("/api/v1/chart-preferences")).items;
}

export async function saveChartPreference(
  tool: ChartAssetKind,
  style: Record<string, unknown>,
): Promise<ChartToolPreference> {
  return (
    await fetchGatewayJson<{ data: ChartToolPreference }>(`/api/v1/chart-preferences/${encodeURIComponent(tool)}`, {
      method: "PUT",
      body: JSON.stringify({ style }),
    })
  ).data;
}
