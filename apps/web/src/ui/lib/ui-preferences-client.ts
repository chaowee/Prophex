import { fetchGatewayJson } from "@/ui/lib/gateway-client";

export type UiPreferenceKey =
  | "alert_sound_muted"
  | "analysis_custom_indicators"
  | "analysis_indicator_mode"
  | "analysis_indicator_preset"
  | "chart_indicators"
  | "chart_layer_view"
  | "chart_right_margin"
  | "chat_tabs"
  | "market_data_onboarding"
  | "workspace_view";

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
