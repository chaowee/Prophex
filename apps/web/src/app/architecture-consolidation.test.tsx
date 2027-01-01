import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import "@/ui/testing/preload-en-copy";
import { AppSidebar } from "@/app/app-sidebar";
import { useGlobalResearchRuntime } from "@/app/use-global-research-runtime";
import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { buildAnalysisSteps } from "@/ui/domains/analysis/analysis-progress-steps/analysis-progress-steps-model";
import { projectAnchoredVwapCurves } from "@/ui/domains/workspace/chart-panel/chart-anchored-vwap-overlay";
import { countBarsBetween } from "@/ui/domains/workspace/chart-panel/chart-utils";
import { buildPulseSummaryModel } from "@/ui/pages/research/research-cockpit-model";
import { extractStrategicCoordinates } from "@/ui/pages/research/research-labels";
import { MOCK_COCKPIT, MOCK_DOC } from "@/ui/pages/research/research-page-test-helper";
import { TaskStatusContext } from "@/ui/streams/task-status-context";
import * as researchClient from "@/ui/domains/research/research-client";
import type { KLineData } from "klinecharts";

describe("架构整合回归：双通道运行时、进度重试与前后端口径对齐", () => {
  it("keeps Evaluator retry stage active instead of frozen on degraded or jumping backward", () => {
    const steps = buildAnalysisSteps(
      {
        core_steps: ["technical", "sentiment", "debate", "judge"],
        role_profile_id: null,
        debate_rounds: 1,
        include_evaluator: true,
      },
      {
        completed_stages: 5,
        total_stages: 7,
        current_index: 5,
        current_label: "final_report",
        current_note: null,
        current_started_at: null,
        current_elapsed_ms: 0,
        last_completed_label: "evaluator",
        completed_labels: [
          "data_gathering",
          "technical_facts",
          "technical",
          "sentiment",
          "debate",
          "judge",
          "final_report",
        ],
        degraded_labels: ["final_report"],
        active_labels: ["final_report"],
      },
      "zh-CN",
    );
    const byId = Object.fromEntries(steps.map((s) => [s.id, s]));
    expect(byId["final_report"]?.state).toBe("active");
  });

  it("shows equal running indicators for workspace and research in AppSidebar without overriding button names", () => {
    render(
      <TaskStatusContext.Provider value={{ status: "running", setStatus: vi.fn() }}>
        <AppSidebar
          navigation={{
            mode: "workspace",
            activeSettingsSection: "models",
            onModeChange: vi.fn(),
            onSettingsSectionChange: vi.fn(),
          }}
          watchlist={{
            filteredSymbols: [],
            isAdding: false,
            showQuotes: false,
            onAddSymbol: vi.fn(),
            onRemoveSymbol: vi.fn(),
            onSearchQueryChange: vi.fn(),
            onSelectSymbol: vi.fn(),
            removingSymbols: new Set(),
            searchQuery: "",
            selectedSymbolId: "",
            watchlistFeedback: null,
          }}
          runtime={{
            gatewayConnected: true,
            providerRuntimeLabel: "DeepSeek",
            runtimeAlert: null,
          }}
          research={{
            researchBusy: true,
          }}
        />
      </TaskStatusContext.Provider>,
    );

    const workspaceBtn = screen.getByRole("button", { name: "工作台" });
    const researchBtn = screen.getByRole("button", { name: "研究" });
    expect(workspaceBtn.getAttribute("data-busy")).toBe("true");
    expect(researchBtn.getAttribute("data-busy")).toBe("true");
  });

  it("probes active research run on gateway connect and adopts 409 conflicts cleanly", async () => {
    const activeRun = {
      run_id: "resrun_existing",
      status: "running" as const,
      stage: "synthesizing",
      detail: "正在综合研报",
      research_id: null,
      error: null,
      started_at: "2026-06-01T00:00:00Z",
      updated_at: "2026-06-01T00:00:02Z",
    };
    const getActiveRunSpy = vi.spyOn(researchClient, "getActiveResearchRun").mockResolvedValue(null);
    const getActiveSyncSpy = vi.spyOn(researchClient, "getActiveResearchSyncJob").mockResolvedValue(null);
    const startRunSpy = vi.spyOn(researchClient, "startResearchRun").mockRejectedValue(
      new GatewayRequestError("已有战略研究任务正在运行。", {
        status: 409,
        kind: "unknown",
        detail: { code: "research_run_active", run_id: "resrun_existing" },
      }),
    );
    const pollRunSpy = vi.spyOn(researchClient, "pollResearchRun").mockResolvedValue(activeRun);

    const { result, unmount } = renderHook(() => useGlobalResearchRuntime({ gatewayConnected: true }));
    await waitFor(() => expect(getActiveRunSpy).toHaveBeenCalledTimes(1));

    await act(async () => {
      await result.current.startRun({
        lens: "panoramic_macro",
        analog_preset: "extreme_oversold_volume",
        lookback_days: 180,
        web_enabled: true,
        output_language: "zh-CN",
      });
    });

    expect(result.current.runStatus?.run_id).toBe("resrun_existing");
    expect(result.current.isBusy).toBe(true);
    unmount();

    getActiveRunSpy.mockRestore();
    getActiveSyncSpy.mockRestore();
    startRunSpy.mockRestore();
    pollRunSpy.mockRestore();
  });

  it("aligns market breadth tone thresholds to backend 65% / 35% constants", () => {
    const id = (k: string) => k;
    const mixedAt62 = buildPulseSummaryModel(
      {
        ...MOCK_COCKPIT,
        market_breadth: { ...MOCK_COCKPIT.market_breadth, status: "ok", advancing_pct: 62 },
      },
      id,
    );
    const bullAt65 = buildPulseSummaryModel(
      {
        ...MOCK_COCKPIT,
        market_breadth: { ...MOCK_COCKPIT.market_breadth, status: "ok", advancing_pct: 65 },
      },
      id,
    );
    const bearAt35 = buildPulseSummaryModel(
      {
        ...MOCK_COCKPIT,
        market_breadth: { ...MOCK_COCKPIT.market_breadth, status: "ok", advancing_pct: 35 },
      },
      id,
    );

    expect(mixedAt62.breadthTone).toBe("neutral");
    expect(bullAt65.breadthTone).toBe("bull");
    expect(bearAt35.breadthTone).toBe("bear");
  });

  it("reads strategic coordinates directly from structured doc.coordinates without card scraping", () => {
    const coords = extractStrategicCoordinates(
      {
        ...MOCK_DOC,
        coordinates: [
          { kind: "macro", value: "Fed Net Liquidity 5.77T" },
          { kind: "volume_profile", value: "POC 64,000" },
        ],
        evidence_cards: [],
      },
      (k) => k,
    );
    expect(coords.map((c) => c.label)).toEqual(["宏观水龙头", "筹码重心", "战略证伪位"]);
    expect(coords[0]?.value).toBe("Fed Net Liquidity 5.77T");
    expect(coords[1]?.value).toBe("POC 64,000");
  });

  it("computes countBarsBetween across intermediate timestamps and future projection, returning null before window", () => {
    const bars: KLineData[] = Array.from({ length: 5 }, (_, i) => ({
      timestamp: 1_000_000 + i * 60_000,
      open: 100,
      high: 101,
      low: 99,
      close: 100,
      volume: 10,
    }));
    // 中间时间戳落入所属 bar，未来时间戳线性外推，窗口之前返回 null。
    expect(countBarsBetween(bars, 1_000_000 + 15_000, 1_000_000 + 3 * 60_000 + 30_000)).toBe(3);
    expect(countBarsBetween(bars, 1_000_000, 1_000_000 + 7 * 60_000)).toBe(7);
    expect(countBarsBetween(bars, 900_000, 1_000_000)).toBeNull();
  });

  it("projects Anchored VWAP primary curve together with ±1σ upper and lower bands", () => {
    const bars: KLineData[] = [
      { timestamp: 0, open: 100, high: 102, low: 98, close: 100, volume: 10 },
      { timestamp: 60_000, open: 100, high: 112, low: 108, close: 110, volume: 10 },
      { timestamp: 120_000, open: 110, high: 122, low: 118, close: 120, volume: 10 },
    ];
    const curves = projectAnchoredVwapCurves(
      {
        getDataList: () => bars,
        convertToPixel: (pts) =>
          (Array.isArray(pts) ? pts : [pts]).map((pt, i) => ({ x: i * 10, y: 500 - (pt.value ?? 0) })),
      },
      0,
    );
    expect(curves.vwap).toHaveLength(3);
    expect(curves.upper).toHaveLength(3);
    expect(curves.lower).toHaveLength(3);
    expect(curves.upper[2]!.y).toBeLessThan(curves.vwap[2]!.y);
    expect(curves.lower[2]!.y).toBeGreaterThan(curves.vwap[2]!.y);
  });
});
