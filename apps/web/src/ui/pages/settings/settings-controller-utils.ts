import type { SettingsDataResponse } from "@/ui/domains/settings/settings-client";

export function emitSettingsUpdated(next: SettingsDataResponse): void {
  window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: next.system } }));
}
