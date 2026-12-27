import type { ErrorFact } from "@/ui/lib/gateway-client";

import type { DiagnosticsSummaryResponse } from "@/ui/domains/settings/settings-client";
import { SettingsDiagnosticsSection } from "./SettingsDiagnosticsSection";
import { SettingsLicenseSection } from "./SettingsLicenseSection";
import { SettingsVersionSection } from "./SettingsVersionSection";
import type { InspectorContent } from "./settings-page-utils";

type Props = {
  busyAction: string | null;
  diagnostics: DiagnosticsSummaryResponse | null;
  diagnosticsError: ErrorFact | null;
  exportDiagnostics: () => Promise<void>;
  isRefreshingDiagnostics?: boolean;
  openLogs: () => Promise<void>;
  refreshDiagnostics: (force?: boolean) => Promise<void>;
  setInspector: (content: InspectorContent | null) => void;
};

/**
 * 设置页「诊断」：运行状态、数据架构与只读声明三节。
 *
 * 诊断/版本/许可都是只读事实与立即动作，没有草稿，所以这一页没有保存与重置。
 */
export function SettingsDiagnosticsPanel({ setInspector, ...diagnosticsProps }: Props) {
  return (
    <div className="system-tools-page">
      <SettingsDiagnosticsSection {...diagnosticsProps} />
      <SettingsVersionSection />
      <SettingsLicenseSection setInspector={setInspector} />
    </div>
  );
}
