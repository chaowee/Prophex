import type { SettingsDataResponse } from "@/ui/domains/settings/settings-client";
import { publishSettingsSnapshot } from "@/ui/domains/settings/settings-store";

export function emitSettingsUpdated(next: SettingsDataResponse): void {
  publishSettingsSnapshot(next, { broadcast: false, dispatchWindowEvent: true });
}
