import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import * as researchClient from "@/ui/domains/research/research-client";
import type { ResearchCockpitResponse, ResearchSyncJob } from "@/generated/gateway-response-contracts";
import { useResearchController } from "./use-research-controller";
import { useResearchRunPolling } from "./use-research-run-polling";
import { useResearchRuntime } from "./use-research-runtime";
import { useResearchSyncJob } from "./use-research-sync-job";

function makeJob(overrides: Partial<ResearchSyncJob> = {}): ResearchSyncJob {
  return {
    job_id: "rsj_1",
    kind: "macro",
    symbol: "BTCUSDT",
    force: false,
    status: "running",
    stage: "macro_source",
    detail: "FRED 1/11",
    progress: { done: 0, total: 3 },
    sources: [
      {
        source: "fred",
        status: "running",
        detail: "FRED 1/11",
        error_code: null,
      },
      {
        source: "yahoo",
        status: "pending",
        detail: null,
        error_code: null,
      },
      {
        source: "deribit",
        status: "pending",
        detail: null,
        error_code: null,
      },
    ],
    result: null,
    error_code: null,
    error_detail: null,
    started_at: "2026-06-01T12:00:00Z",
    updated_at: "2026-06-01T12:00:00Z",
    ...overrides,
  };
}

describe("useResearchSyncJob", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.restoreAllMocks();
    vi.spyOn(researchClient, "getActiveResearchSyncJob").mockResolvedValue(null);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("polls through transient errors with backoff until completion", async () => {
    const onTerminal = vi.fn();
    vi.spyOn(researchClient, "startResearchSyncJob").mockResolvedValue(makeJob());
    vi.spyOn(researchClient, "getResearchSyncJob")
      .mockRejectedValueOnce(new Error("transient blip"))
      .mockResolvedValueOnce(makeJob({ status: "completed", stage: "done", progress: { done: 3, total: 3 } }));

    const { result } = renderHook(() => useResearchSyncJob({ onTerminal }));
    await act(async () => {
      await result.current.startJob({ kind: "macro", symbol: "BTCUSDT", force: false });
    });
    expect(result.current.isActive).toBe(true);

    // 第一次 1s 轮询遇到瞬时错误：不停表，标记 pollError 并退避至 2s
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(result.current.pollError).toBe(true);
    expect(result.current.isActive).toBe(true);
    expect(onTerminal).not.toHaveBeenCalled();

    // 退避 2s 后恢复并完成
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    expect(result.current.pollError).toBe(false);
    expect(result.current.isActive).toBe(false);
    expect(result.current.job?.status).toBe("completed");
    expect(onTerminal).toHaveBeenCalledTimes(1);
  });

  it("clears job and unlocks UI on 404 (gateway restart)", async () => {
    const onLost = vi.fn();
    vi.spyOn(researchClient, "startResearchSyncJob").mockResolvedValue(makeJob());
    vi.spyOn(researchClient, "getResearchSyncJob").mockRejectedValueOnce(
      new GatewayRequestError("Not found", { status: 404, kind: "not_found" }),
    );

    const { result } = renderHook(() => useResearchSyncJob({ onLost }));
    await act(async () => {
      await result.current.startJob({ kind: "macro", symbol: "BTCUSDT", force: false });
    });
    expect(result.current.isActive).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(result.current.isActive).toBe(false);
    expect(result.current.job).toBeNull();
    expect(onLost).toHaveBeenCalledWith("rsj_1");
  });

  it("adopts active job on 409 conflict and on remount without cancelling on unmount", async () => {
    const onAdopted = vi.fn();
    const cancelSpy = vi
      .spyOn(researchClient, "cancelResearchSyncJob")
      .mockResolvedValue(makeJob({ status: "cancelled" }));
    vi.spyOn(researchClient, "startResearchSyncJob").mockRejectedValueOnce(
      new GatewayRequestError("Conflict", {
        status: 409,
        kind: "unknown",
        detail: { job_id: "rsj_active_99" },
      }),
    );
    const activeJob = makeJob({ job_id: "rsj_active_99", detail: "YAHOO 4/8" });
    vi.spyOn(researchClient, "getResearchSyncJob").mockResolvedValue(activeJob);

    const { result, unmount } = renderHook(() => useResearchSyncJob({ onAdopted }));
    await act(async () => {
      await result.current.startJob({ kind: "breadth", symbol: "BTCUSDT", force: true });
    });
    expect(onAdopted).toHaveBeenCalledWith(activeJob);
    expect(result.current.job?.job_id).toBe("rsj_active_99");

    unmount();
    expect(cancelSpy).not.toHaveBeenCalled();

    // 重新挂载时自动接管活跃任务
    vi.spyOn(researchClient, "getActiveResearchSyncJob").mockResolvedValueOnce(activeJob);
    const remounted = renderHook(() => useResearchSyncJob());
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(remounted.result.current.job?.job_id).toBe("rsj_active_99");
    expect(remounted.result.current.isActive).toBe(true);
  });
});

describe("useResearchRunPolling", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("retries with backoff on transient poll failure and stops cleanly on 404", async () => {
    const onCompleted = vi.fn();
    const onErrorMessage = vi.fn();
    const onStartError = vi.fn();
    const onCancelError = vi.fn();
    const onLost = vi.fn();
    vi.spyOn(researchClient, "startResearchRun").mockResolvedValue({
      run_id: "resrun_1",
      status: "running",
      stage: "synthesizing",
      detail: "正在综合研报",
      started_at: "2026-06-01T12:00:00Z",
      updated_at: "2026-06-01T12:00:00Z",
      research_id: null,
      error: null,
    });
    vi.spyOn(researchClient, "pollResearchRun")
      .mockRejectedValueOnce(new Error("temporary network drop"))
      .mockRejectedValueOnce(new GatewayRequestError("Missing", { status: 404, kind: "not_found" }));

    const { result } = renderHook(() =>
      useResearchRunPolling({ onCompleted, onErrorMessage, onStartError, onCancelError, onLost }),
    );
    await act(async () => {
      await result.current.startRun({
        lens: "panoramic_macro",
        analog_preset: "extreme_oversold_volume",
        lookback_days: 180,
        web_enabled: true,
        output_language: "zh-CN",
      });
    });
    expect(result.current.runStatus?.status).toBe("running");

    // 1.2s 瞬时异常：保留 running 状态并展示 pollError
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_200);
    });
    expect(result.current.pollError).toBe(true);
    expect(result.current.runStatus?.status).toBe("running");

    // 3s 退避后收到 404：停表清空并通知 onLost
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    expect(result.current.runStatus).toBeNull();
    expect(result.current.pollError).toBe(false);
    expect(onLost).toHaveBeenCalledTimes(1);
  });
});

describe("useResearchController refresh race guard", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(researchClient, "getActiveResearchSyncJob").mockResolvedValue(null);
    vi.spyOn(researchClient, "listResearchDocuments").mockResolvedValue([]);
  });

  it("discards stale out-of-order cockpit responses so older data never overwrites newer state", async () => {
    let resolveFirst!: (val: ResearchCockpitResponse) => void;
    let resolveSecond!: (val: ResearchCockpitResponse) => void;
    const baseCockpit = (symbol: string): ResearchCockpitResponse => ({
      as_of: "2026-06-01T12:00:00Z",
      symbol,
      macro: {
        as_of: "2026-06-01T12:00:00Z",
        regime: "insufficient",
        pressure: "unknown",
        summary: "",
        metrics: [],
        correlations: [],
        sources: [],
        data_gaps: [],
      },
      volume_profile: {
        symbol,
        timeframe: "1d",
        lookback_days: 180,
        bars_scanned: 0,
        status: "no_data",
        current_in_lvn: false,
        hvn_bands: [],
        lvn_bands: [],
        buckets: [],
        start_at: null,
        end_at: null,
        current_price: null,
        poc_price: null,
        vah_price: null,
        val_price: null,
      },
      session_flow: {
        symbol,
        timeframe: "1h",
        lookback_days: 30,
        bars_scanned: 0,
        taker_coverage_pct: 0,
        status: "no_data",
        dominant_side: "balanced",
        sessions: [],
        start_at: null,
        end_at: null,
        dominant_session: null,
      },
      historical_analogs: {
        symbol,
        preset: "extreme_oversold_volume",
        rule_description: "",
        status: "no_data",
        history_days_covered: 0,
        min_history_days_required: 365,
        sample_count: 0,
        min_samples_required: 5,
        failed_sample_dates: [],
        win_rate_30d_pct: null,
        win_rate_90d_pct: null,
        median_return_30d_pct: null,
        median_return_90d_pct: null,
        retest_rate_30d_pct: null,
        median_mae_30d_pct: null,
        median_mfe_90d_pct: null,
        matches: [],
        as_of: null,
      },
      option_wall: {
        currency: "BTC",
        status: "never_synced",
        total_call_oi: 0,
        total_put_oi: 0,
        top_call_strikes: [],
        top_put_strikes: [],
        major_expiries: [],
        captured_at: null,
        underlying_price: null,
        put_call_ratio: null,
        avg_mark_iv: null,
        strike_distribution: [],
        error_detail: null,
      },
      market_breadth: {
        status: "not_scanned",
        universe_size: 0,
        candidates: [],
        captured_at: null,
        advancing_pct: null,
        median_change_24h_pct: null,
        median_funding_rate: null,
        btc_volume_share_pct: null,
        above_ma20_pct: null,
        regime_note: null,
        error_detail: null,
      },
      suggested_topics: [],
      cycle_position: null,
      report_review: null,
      active_anchor: null,
      tripped_anchor_notice: null,
    });

    vi.spyOn(researchClient, "loadResearchCockpit")
      .mockImplementationOnce(
        () =>
          new Promise<ResearchCockpitResponse>((r) => {
            resolveFirst = r;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise<ResearchCockpitResponse>((r) => {
            resolveSecond = r;
          }),
      );

    const { result } = renderHook(() => {
      const researchRuntime = useResearchRuntime({ enabled: false });
      return useResearchController({ language: "zh-CN", researchRuntime });
    });
    act(() => result.current.setFocusSymbol("ETHUSDT"));

    // 第二个请求（ETHUSDT）先返回，第一个请求（BTCUSDT）后返回：旧响应必须被丢弃
    await act(async () => {
      resolveSecond(baseCockpit("ETHUSDT"));
      await Promise.resolve();
    });
    expect(result.current.cockpit?.symbol).toBe("ETHUSDT");

    await act(async () => {
      resolveFirst(baseCockpit("BTCUSDT"));
      await Promise.resolve();
    });
    expect(result.current.cockpit?.symbol).toBe("ETHUSDT");
  });
});
