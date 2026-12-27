import { act, renderHook, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  createTask: vi.fn(),
  loadTask: vi.fn(),
  cancelTask: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/task-client", () => ({
  createTask: mocks.createTask,
  loadTask: mocks.loadTask,
  cancelTask: mocks.cancelTask,
}));

import { useWorkspaceAnalysisActions } from "./use-workspace-analysis-actions";
import { NotificationTestWrapper } from "@/ui/notifications/notification-test-wrapper";

function options(overrides: Record<string, unknown> = {}) {
  return {
    analysisTimeframe: "1h" as const,
    objectiveTimeframe: "4h" as const,
    isCancelling: false,
    isStarting: false,
    outputLanguage: "zh-CN" as const,
    positionInputs: { accountCapital: "1000", riskPerTrade: "5" },
    positionState: "empty" as const,
    referenceReportId: "",
    referenceTimeframes: ["1d", "4h", "1h"] as ("1d" | "4h" | "1h")[],
    selectedSymbolId: "BTCUSDT",
    setIsCancelling: vi.fn(),
    setIsHistoryModalOpen: vi.fn(),
    setIsStarting: vi.fn(),
    setReferenceReportId: vi.fn(),
    setTask: vi.fn(),
    task: null,
    ...overrides,
  };
}

function notificationText() {
  return screen
    .queryAllByTestId("notification-card")
    .map((card) => card.textContent ?? "")
    .join(" ");
}

function renderActions(overrides: Record<string, unknown> = {}) {
  return renderHook(() => useWorkspaceAnalysisActions(options(overrides)), {
    wrapper: NotificationTestWrapper,
  });
}

describe("useWorkspaceAnalysisActions", () => {
  beforeEach(() => {
    mocks.createTask.mockReset();
    mocks.loadTask.mockReset();
    mocks.createTask.mockResolvedValue({ task_id: "t1" });
    mocks.loadTask.mockResolvedValue({ task_id: "t1" });
  });

  it("always sends the full analysis pipeline", async () => {
    // 分析步骤是产品的方法：工作台不再有步骤开关，载荷固定为完整管线。
    const { result } = renderActions();

    expect(result.current.workflow.core_steps).toEqual(["technical", "sentiment", "debate", "judge"]);
    expect(result.current.workflow.role_profile_id).toBe("long_short_split");

    await act(async () => {
      await result.current.startAnalysis();
    });

    expect(mocks.createTask).toHaveBeenCalledTimes(1);
    expect(mocks.createTask.mock.calls[0]?.[0].workflow.core_steps).toEqual([
      "technical",
      "sentiment",
      "debate",
      "judge",
    ]);
  });

  it("derives the position step from valid inputs and sends the capital with the per-run risk", async () => {
    const { result } = renderActions({ positionState: "valid" as const });

    expect(result.current.workflow.core_steps).toContain("position");
    await act(async () => {
      await result.current.startAnalysis();
    });

    const payload = mocks.createTask.mock.calls[0]?.[0];
    expect(payload.workflow.core_steps).toContain("position");
    expect(payload.position_inputs).toEqual({ account_capital: "1000", risk_per_trade: "5" });
  });

  it("refuses to start with a non-empty but invalid capital instead of silently disabling position", async () => {
    const { result } = renderActions({
      positionInputs: { accountCapital: "abc", riskPerTrade: "5" },
      positionState: "invalid" as const,
    });

    await act(async () => {
      await result.current.startAnalysis();
    });

    expect(mocks.createTask).not.toHaveBeenCalled();
    // 原因已经由「本次分析」卡片的 role=alert 逐字说明；程序化路径不再重复一条 toast。
    expect(notificationText()).not.toContain("本次本金或单笔风险无效");
  });

  it("sends the derived reference set, unchanged", async () => {
    // 参考集随分析尺度推导：送出去的就是界面显示的那一组，不由前端补算——
    // 去重与"剔掉与主周期相同的项"仍是网关的事（`TaskCreateRequest.normalize_timeframes`）。
    const { result } = renderActions({ analysisTimeframe: "1h", referenceTimeframes: ["1w", "3d"] });

    await act(async () => {
      await result.current.startAnalysis();
    });

    expect(mocks.createTask.mock.calls[0]?.[0].reference_timeframes).toEqual(["1w", "3d"]);
    expect(mocks.createTask.mock.calls[0]?.[0].timeframe).toBe("1h");
  });

  it("forwards per-run risk_per_trade even when capital is empty", async () => {
    const { result } = renderActions({
      positionInputs: { accountCapital: "", riskPerTrade: "2.25", riskNumber: 2.25 },
      positionState: "empty" as const,
    });

    await act(async () => {
      await result.current.startAnalysis();
    });

    const payload = mocks.createTask.mock.calls[0]?.[0];
    expect(payload.position_inputs).toBeNull();
    expect(payload.risk_per_trade).toBe(2.25);
  });

  it("sends symmetric null/value indicator payloads in preset and custom modes", async () => {
    const presetHook = renderActions({
      indicatorMode: "preset" as const,
      indicatorPreset: "trend_breakout" as const,
      customIndicators: [{ type: "ema" as const, params: [20, 50] }],
    });
    await act(async () => {
      await presetHook.result.current.startAnalysis();
    });
    const presetPayload = mocks.createTask.mock.calls[0]?.[0];
    expect(presetPayload.indicator_mode).toBe("preset");
    expect(presetPayload.indicator_preset).toBe("trend_breakout");
    expect(presetPayload.custom_indicators).toBeNull();

    const customHook = renderActions({
      indicatorMode: "custom" as const,
      indicatorPreset: "balanced" as const,
      customIndicators: [
        { type: "ema" as const, params: [20, 50] },
        { type: "vwap" as const, params: [20, 2] },
      ],
    });
    await act(async () => {
      await customHook.result.current.startAnalysis();
    });
    const customPayload = mocks.createTask.mock.calls[1]?.[0];
    expect(customPayload.indicator_mode).toBe("custom");
    expect(customPayload.indicator_preset).toBeNull();
    expect(customPayload.custom_indicators).toEqual([
      { type: "ema", params: [20, 50] },
      { type: "vwap", params: [20, 2] },
    ]);
  });
});

describe("建任务与读状态这两步的失败分开说", () => {
  it("任务已经建起来、只是这次没读回状态时，不说「启动失败」", async () => {
    // 以前这两步共用一个 catch：读状态失败也说成启动失败，于是用户以为什么都没发生、再点一次。
    mocks.createTask.mockReset();
    mocks.loadTask.mockReset();
    mocks.createTask.mockResolvedValue({ task_id: "t9" });
    mocks.loadTask.mockRejectedValue(new Error("offline"));
    const { result } = renderActions();

    await act(async () => {
      await result.current.startAnalysis();
    });

    expect(mocks.createTask).toHaveBeenCalledTimes(1);
    const message = notificationText();
    expect(message).toContain("任务已经建起来了");
    expect(message).not.toContain("启动失败");
  });

  it("reports a cancel failure as a notification", async () => {
    mocks.cancelTask.mockRejectedValue(new Error("offline"));
    const { result } = renderActions({ task: { task_id: "t1" } as never });

    await act(async () => {
      await result.current.cancelAnalysis();
    });

    expect(mocks.cancelTask).toHaveBeenCalledWith("t1");
    expect(notificationText()).toContain("分析任务");
  });
});
