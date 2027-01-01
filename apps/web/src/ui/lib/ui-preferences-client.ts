import type { UiPreferenceKey } from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";

export type { UiPreferenceKey };

interface UiPreferenceRecord {
  key: string;
  payload: unknown;
  updated_at: string;
}

interface UiPreferencesPage {
  items: UiPreferenceRecord[];
  total: number;
}

export async function loadUiPreferences(): Promise<Record<string, unknown>> {
  const page = await fetchGatewayJson<UiPreferencesPage>("/api/v1/ui-preferences");
  return Object.fromEntries(page.items.map((item) => [item.key, item.payload]));
}

export async function saveUiPreference(key: UiPreferenceKey, payload: unknown): Promise<void> {
  await fetchGatewayJson(`/api/v1/ui-preferences/${encodeURIComponent(key)}`, {
    method: "PUT",
    body: JSON.stringify({ payload }),
  });
}
