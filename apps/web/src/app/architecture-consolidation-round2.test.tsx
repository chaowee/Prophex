import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { parseReportPriceRange } from "@/ui/domains/report/report-numbers";
import * as taskClient from "@/ui/domains/workspace/task-client";
import { useTacticalTaskRuntime } from "@/ui/domains/workspace/use-tactical-task-runtime";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import * as desktopBridge from "@/ui/lib/desktop-bridge";
import { writeAlertSoundMuted } from "@/ui/lib/alert-sound";
import * as uiPrefsClient from "@/ui/lib/ui-preferences-client";
import {
  applyUiPreferencesSnapshot,
  markUiPreferencesReady,
  resetUiPreferencesStore,
} from "@/ui/lib/ui-preferences-store";

function makeTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    task_id: "task_bg_1",
    symbol: "ETHUSDT",
    output_language: "zh-CN",
    risk_per_trade: null,
    status: "running",
    workflow_snapshot: {
      core_steps: ["technical"],
      role_profile_id: null,
      debate_rounds: 0,
      include_evaluator: false,
    },
    active_stage: "technical",
    stage_progress: {
      completed_stages: 0,
      total_stages: 1,
      current_index: 0,
      current_label: null,
      current_note: null,
      current_elapsed_ms: 0,
      completed_labels: [],
      active_labels: [],
      degraded_labels: [],
      current_started_at: null,
      last_completed_label: null,
    },
    report_id: null,
    error: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    queued_at: null,
    started_at: "2026-01-01T00:00:00Z",
    finished_at: null,
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 2,
    estimated_wait_seconds: null,
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  resetUiPreferencesStore();
});

describe("Wave 1 架构治理回归", () => {
  it("parses scientific-notation price ranges with ~ and .. without splitting e-5", () => {
    expect(parseReportPriceRange("1.2e-5 ~ 1.5e-5")).toEqual(["1.2e-5", "1.5e-5"]);
    expect(parseReportPriceRange("1.2e-5 .. 1.5e-5")).toEqual(["1.2e-5", "1.5e-5"]);
    expect(parseReportPriceRange("1.2e-5")).toEqual(["1.2e-5", "1.2e-5"]);
  });

  it("waits for ui-preference PUT before notifying desktop shell on mute toggle", async () => {
    applyUiPreferencesSnapshot({ alert_sound_muted: false });
    markUiPreferencesReady();
    let resolvePut!: () => void;
    vi.spyOn(uiPrefsClient, "saveUiPreference").mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          resolvePut = resolve;
        }),
    );
    const notifySpy = vi.spyOn(desktopBridge, "notifyDesktopStateChanged").mockImplementation(() => undefined);

    writeAlertSoundMuted(true);
    await Promise.resolve();
    expect(notifySpy).not.toHaveBeenCalled();

    resolvePut();
    await vi.waitFor(() => {
      expect(notifySpy).toHaveBeenCalledTimes(1);
    });
  });

  it("tracks non-focused symbol task in shell tactical runtime and notifies on individual symbol settlement", async () => {
    vi.useFakeTimers();
    const onSymbolStateChanged = vi.fn();
    vi.spyOn(taskClient, "loadTask").mockResolvedValue(
      makeTask({
        task_id: "task_eth",
        symbol: "ETHUSDT",
        status: "completed",
        report_id: "rpt_eth",
      }),
    );

    const { result } = renderHook(() =>
      useTacticalTaskRuntime({
        focusedSymbolId: "BTCUSDT",
        foregroundMounted: true,
        onSymbolStateChanged,
      }),
    );

    act(() => {
      result.current.registerTask(makeTask({ task_id: "task_btc", symbol: "BTCUSDT", status: "running" }));
      result.current.registerTask(makeTask({ task_id: "task_eth", symbol: "ETHUSDT", status: "running" }));
    });
    expect(result.current.activeSymbols).toEqual(["BTCUSDT", "ETHUSDT"]);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });

    // ETHUSDT 后台完成时即使 BTCUSDT 仍在运行，也必须精确通知刷新 ETHUSDT 的侧栏状态。
    expect(result.current.tasksBySymbol.ETHUSDT?.status).toBe("completed");
    expect(result.current.activeSymbols).toEqual(["BTCUSDT"]);
    expect(onSymbolStateChanged).toHaveBeenCalledWith("ETHUSDT");
  });

  it("propagates saveSettings into reactive settings-store with zero extra GET requests", async () => {
    const { saveSettings, loadSettings } = await import("@/ui/domains/settings/settings-client");
    const { useSettingsSnapshot, resetSettingsStore } = await import("@/ui/domains/settings/settings-store");
    resetSettingsStore();

    const makeSettings = (language: import("@/generated/gateway-contracts").OutputLanguage) => ({
      system: { language, gateway_sync_interval_seconds: 30 },
      model: {
        provider_id: "deepseek",
        base_url: "https://api.deepseek.com",
        model: "deepseek-reasoner",
        thinking_level: "high",
        output_format: "json",
        api_key_present: true,
        runtime_status: "connected",
        available_models: ["deepseek-reasoner"],
        error_message: null,
        last_checked_at: null,
      },
      chat_model: { model: "deepseek-reasoner", thinking_level: "high" },
      trading_profile: { risk_per_trade_percent: "2" },
      workflow_defaults: {
        queue_timeout_seconds: 60,
        provider_request_timeout_seconds: 1800,
        analysis_global_timeout_seconds: 7200,
      },
      prompt_templates: [],
      capabilities: { chat_vision_models: [] },
    });

    let getCount = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      const method = (init?.method ?? "GET").toUpperCase();
      if (method === "GET") {
        getCount += 1;
        return new Response(JSON.stringify({ data: makeSettings("zh-CN") }), { status: 200 });
      }
      return new Response(JSON.stringify({ data: makeSettings("en-US") }), { status: 200 });
    });

    const { result } = renderHook(() => useSettingsSnapshot());
    await act(async () => {
      await loadSettings({ force: true });
    });
    expect(getCount).toBe(1);
    expect(result.current?.system.language).toBe("zh-CN");

    const updated = makeSettings("en-US");
    await act(async () => {
      await saveSettings({
        system: updated.system,
        model: updated.model,
        chat_model: updated.chat_model,
        trading_profile: updated.trading_profile,
        workflow_defaults: updated.workflow_defaults,
      } as never);
    });

    expect(result.current?.system.language).toBe("en-US");
    expect(getCount).toBe(1);
    fetchSpy.mockRestore();
  });

  it("extracts structured errorCode and 409 conflict IDs through shared gateway-client helpers", async () => {
    const { extractGatewayConflictId, GatewayRequestError, unpackGatewayError } =
      await import("@/ui/lib/gateway-client");
    const unpacked = unpackGatewayError(
      { detail: { error: "market_download_conflict", message: "已有下载在跑", detail: { job_id: "dl_42" } } },
      "fallback",
    );
    expect(unpacked.errorCode).toBe("market_download_conflict");
    const err = new GatewayRequestError(unpacked.message, {
      status: 409,
      kind: "unknown",
      detail: unpacked.detail,
      errorCode: unpacked.errorCode,
    });
    expect(extractGatewayConflictId(err, "job_id")).toBe("dl_42");
    expect(extractGatewayConflictId(err, "run_id")).toBeNull();
  });

  it("enforces positivity and ascending bounds in parseReportPriceRange", () => {
    expect(parseReportPriceRange("92000 - 91000")).toEqual(["91000", "92000"]);
    expect(parseReportPriceRange("1.5e-5 - 1.2e-5")).toEqual(["1.2e-5", "1.5e-5"]);
    expect(parseReportPriceRange("-5")).toBeNull();
    expect(parseReportPriceRange("-5", "100")).toEqual(["100", "100"]);
  });
});
