import { vi } from "vitest";

import type { SettingsDataResponse } from "@/ui/domains/settings/settings-client";

/**
 * SettingsPage 测试的共享 mock 脚手架（同族：主测试文件顶到 500 行预算后，
 * 把与断言无关的 mock 装置搬出来）。`vi.mock` 的工厂里经动态 import 取这里的包——
 * 工厂被提升、不能闭包引用测试文件的顶层变量，所以包必须住在本模块。
 */
export const clientActions = {
  loadSettings: vi.fn(),
  saveSettings: vi.fn(),
  testModel: vi.fn(),
  refreshModelModels: vi.fn(),
  clearModelKey: vi.fn(),
  resetSettings: vi.fn(),
  loadDiagnosticsSummary: vi.fn(),
  loadSystemLogs: vi.fn(),
  loadMigrations: vi.fn(),
  loadRuntimeStatus: vi.fn(),
  exportDiagnosticsBundle: vi.fn(),
};

export const marketDataActions = {
  loadMarketDataCoverage: vi.fn(),
  // 行情数据面板挂载时还会问一次"现在有没有在跑的下载"（重挂即接管）：同样不 mock 就会发真实请求。
  loadActiveMarketDataDownload: vi.fn().mockResolvedValue(null),
};

export function stubCoreActions(settings: SettingsDataResponse) {
  clientActions.loadSettings.mockResolvedValue(settings);
  clientActions.saveSettings.mockResolvedValue(settings);
  clientActions.resetSettings.mockResolvedValue(settings);
  clientActions.loadRuntimeStatus.mockResolvedValue({
    app_name: "Prophex Gateway",
    version: "0.1.0",
    environment: "development",
    runtime_mode: "live",
    readiness_status: "ok",
    started_at: "2026-07-17T00:00:00Z",
    state_dir: "D:\\Prophex\\.runtime\\local-state",
    discovery_file: "D:\\Prophex\\.runtime\\local-state\\discovery.json",
    database_file: "D:\\Prophex\\.runtime\\local-state\\prophex.db",
    schema_version: 1,
    migration_status: "applied",
    token_required: true,
    status_code: "runtime_ok",
  });
}

export function stubModelActions(settings: SettingsDataResponse) {
  const modelResponse = {
    ok: true,
    message: "ok",
    runtime: settings.model,
    available_models: settings.model.available_models,
  };
  clientActions.testModel.mockResolvedValue(modelResponse);
  clientActions.refreshModelModels.mockResolvedValue(modelResponse);
  clientActions.clearModelKey.mockResolvedValue(modelResponse);
}

export function stubDiagnosticsActions() {
  clientActions.loadDiagnosticsSummary.mockResolvedValue({
    overall_status: "ok",
    updated_at: "2026-07-17T00:00:00Z",
    checks: [],
  });
  clientActions.loadSystemLogs.mockResolvedValue([
    {
      ts: "2026-07-17T00:00:00Z",
      level: "INFO",
      source: "gateway",
      message: "ready",
      task_id: null,
      persona: null,
      symbol: null,
      report_id: null,
      request_id: null,
      context: { field: "workflow.debate_rounds", reason: "must be >= 1" },
    },
  ]);
  clientActions.loadMigrations.mockResolvedValue({
    app_version: "0.4.3",
    schema_version: 1,
    status: "up_to_date",
    last_migrated_at: "2026-07-17T00:00:00Z",
    message: "当前无需迁移",
  });
  clientActions.exportDiagnosticsBundle.mockResolvedValue({
    ok: true,
    message: "诊断摘要已导出",
    file_path: "/tmp/diag.zip",
  });
}
