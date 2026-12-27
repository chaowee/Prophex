import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { toChartAssetDraft } from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import type { ChartAsset, ChartAssetDraft } from "@/ui/domains/workspace/chart-panel";

export async function loadChartAssets(symbol: string): Promise<ChartAsset[]> {
  const response = await fetchGatewayJson<{ items: ChartAsset[] }>(
    `/api/v1/chart/assets?symbol=${encodeURIComponent(symbol)}`,
  );
  return response.items;
}

export type ChartAssetCreateDraft = ChartAssetDraft & { asset_id: string };

export async function createChartAsset(symbol: string, draft: ChartAssetCreateDraft): Promise<ChartAsset> {
  const response = await fetchGatewayJson<{ data: ChartAsset }>("/api/v1/chart/assets", {
    method: "POST",
    body: JSON.stringify({ symbol, ...draft }),
  });
  return response.data;
}

export async function deleteChartAsset(assetId: string): Promise<void> {
  // 软删除：网关回 `data: false` 意思是"没删到东西"——通常是被另一个窗口先删了，
  // 那正是用户要的最终状态，所以这里不据此改口（图上的移除由调用方乐观处理）。
  await fetchGatewayJson<{ data: boolean }>(`/api/v1/chart/assets/${encodeURIComponent(assetId)}`, {
    method: "DELETE",
  });
}

type ChartAssetRestoreResult = ChartAsset & { restored_paused_alerts?: number };

/** 撤销删除：恢复**同一个** asset_id，而不是另建一条内容相同的资产。 */
export async function restoreChartAsset(assetId: string): Promise<ChartAssetRestoreResult> {
  const response = await fetchGatewayJson<{ data: ChartAssetRestoreResult }>(
    `/api/v1/chart/assets/${encodeURIComponent(assetId)}/restore`,
    { method: "POST" },
  );
  return response.data;
}

export async function updateChartAsset(object: ChartAsset): Promise<ChartAsset> {
  const payload = toChartAssetDraft(object);
  const response = await fetchGatewayJson<{ data: ChartAsset }>(
    `/api/v1/chart/assets/${encodeURIComponent(object.asset_id)}`,
    { method: "PATCH", body: JSON.stringify({ ...payload, version: object.version }) },
  );
  return response.data;
}
