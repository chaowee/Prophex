import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceAnalysisWorkbench } from "./WorkspaceAnalysisWorkbench";
import type { TaskResponse } from "./task-client";
import { makePositionGroup } from "./trading-profile-test-fixture";
import { workbenchProps } from "./workspace-analysis-workbench-test-helper";

describe("WorkspaceAnalysisWorkbench · 本次分析", () => {
  it("shows the per-run capital and risk, prefilled from the saved default", () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    expect(screen.getByRole("region", { name: "本次分析" })).toBeTruthy();
    expect((screen.getByLabelText("本次本金") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("本次单笔风险百分数") as HTMLInputElement).value).toBe("5");
    // 预填值自己说话；三句机制复读已退场，常驻文案里不再出现它们。
    expect(screen.queryByText(/来自设置/)).toBeNull();
    expect(screen.queryByText(/不保存/)).toBeNull();
    expect(screen.queryByText(/都有效才启用/)).toBeNull();
    // 判断侧那份偏好表单不再存在：右栏没有"保存/放弃"，也没有"交易偏好"那一块。
    expect(screen.queryByText("交易偏好")).toBeNull();
    expect(screen.queryByRole("button", { name: /保存交易偏好/ })).toBeNull();
  });

  it("disables start when the entered capital is non-empty but invalid", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "0", state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    // 唯一原因落在「本次分析」卡片的 role=alert；按钮旁不再重复第二句。
    expect(screen.getByText(/本次本金与单笔风险都要是有效数字/)).toBeTruthy();
  });

  it("disables start when the risk is out of range", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "1000", riskPerTrade: "0", state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/本次本金与单笔风险都要是有效数字/)).toBeTruthy();
  });

  it("says the default risk was not read without blocking this run", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ riskDefaultMissing: true }),
        })}
      />,
    );

    expect(screen.getByText(/默认风险这次没读到/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("blocks start with a risk-specific alert when capital is empty and risk is invalid", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "", riskPerTrade: "0", riskNumber: null, state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("本次单笔风险需为 0–100 之间的有效数字。");
  });

  it("strips emphasis markers and displays 3-state ruling summary on the selected reference report", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          reference: {
            report_id: "rpt_ref",
            task_id: "t_ref",
            symbol: "BTCUSDT",
            status: "completed",
            output_language: "zh-CN",
            created_at: "2026-11-28T09:00:00Z",
            updated_at: "2026-11-28T09:00:00Z",
            ruling_state: "resting_watch",
            summary: {
              direction: "neutral",
              confidence: "50%",
              primary_timeframe: "1d",
              thesis: "反弹未进入**61074.86-62206.90**供应带前，--空头结构--谈不上被破坏。",
            },
            execution_plans: {
              selected_direction: "neutral",
              ruling_state: "resting_watch",
              resting_plan_id: "short_range",
              candidates: [
                {
                  plan_id: "short_range",
                  direction: "short",
                  setup: "range_reversion",
                  entry_zone: "73012.49 - 76168.80",
                  entry_price_hint: "73012.49",
                  status: "watch_only",
                  grade: "C",
                  targets: ["61956.30"],
                },
              ],
            },
          },
        })}
      />,
    );

    const summary = screen.getByTestId("reference-report-summary");
    expect(summary.textContent).toContain("1天 · 观察 · 50% · 右侧挂单观察 · 区间回踩");
    expect(summary.textContent).toContain("反弹未进入61074.86-62206.90供应带前，空头结构谈不上被破坏。");
    expect(summary.textContent).not.toContain("**");
    expect(summary.textContent).not.toContain("--空头结构--");
  });

  it("announces parallel wave stages together and keeps completed report cards out of the analysis tab", () => {
    const waveTask: TaskResponse = {
      task_id: "t_wave",
      symbol: "BTCUSDT",
      output_language: "zh-CN",
      status: "running",
      workflow_snapshot: {
        core_steps: ["technical", "sentiment", "debate"],
        role_profile_id: "long_short_split",
        debate_rounds: 1,
        include_evaluator: true,
      },
      active_stage: "sentiment",
      stage_progress: {
        completed_stages: 2,
        total_stages: 8,
        current_index: 4,
        current_label: "sentiment",
        active_labels: ["technical", "sentiment"],
        current_note: null,
        current_elapsed_ms: 500,
        last_completed_label: "technical_facts",
        completed_labels: ["data_gathering", "technical_facts"],
        degraded_labels: [],
      },
      report_id: null,
      error: null,
      created_at: "2026-11-28T10:00:00Z",
      updated_at: "2026-11-28T10:00:10Z",
      queued_at: null,
      started_at: "2026-11-28T10:00:00Z",
      finished_at: null,
      cancel_requested_at: null,
      restart_count: 0,
      queue_position: null,
      queue_capacity: 1,
      estimated_wait_seconds: null,
    };
    const { rerender } = render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: waveTask })} />);

    expect(screen.getByText("技术面分析 · 市场情绪分析")).toBeTruthy();
    const activeSteps = within(screen.getByRole("list", { name: "分析阶段" }))
      .getAllByRole("listitem")
      .filter((item) => item.getAttribute("data-state") === "active");
    expect(activeSteps.map((item) => item.textContent)).toEqual(["技术面分析", "市场情绪分析"]);

    rerender(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          task: {
            ...waveTask,
            status: "completed",
            active_stage: null,
            report_id: "rpt_done",
            finished_at: "2026-11-28T10:01:00Z",
            stage_progress: { ...waveTask.stage_progress, active_labels: [], current_label: null },
          },
        })}
      />,
    );

    expect(screen.queryByTestId("analysis-completed-card")).toBeNull();
    expect(screen.queryByText(/最新完成报告/)).toBeNull();
  });

  it("switches between school presets and opens the decoupled custom indicator scheme modal", async () => {
    const onIndicatorModeChange = vi.fn();
    const onIndicatorPresetChange = vi.fn();
    const onCustomIndicatorsChange = vi.fn();
    const { rerender } = render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "preset",
          indicatorPreset: "balanced",
          onIndicatorModeChange,
          onIndicatorPresetChange,
          onCustomIndicatorsChange,
        })}
      />,
    );

    expect(screen.getByTestId("analysis-preset-balanced").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByTestId("analysis-preset-trend_breakout"));
    expect(onIndicatorPresetChange).toHaveBeenCalledWith("trend_breakout");

    fireEvent.click(screen.getByRole("radio", { name: "自定义方案" }));
    expect(onIndicatorModeChange).toHaveBeenCalledWith("custom");

    rerender(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "custom",
          customIndicators: [{ type: "vwap", params: [20, 2] }],
          indicatorInstances: [
            { id: "c1", type: "boll", params: [20, 2] },
            { id: "c2", type: "rsi", params: [14] },
          ],
          onCustomIndicatorsChange,
        })}
      />,
    );

    expect(screen.getByTestId("analysis-indicator-summary").textContent).toContain("已配置 1 项：VWAP(20,2)");
    fireEvent.click(screen.getByTestId("open-custom-indicators"));
    const modal = await screen.findByTestId("analysis-custom-indicators-modal");
    fireEvent.click(within(modal).getByRole("button", { name: "移除 VWAP(20,2)" }));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([]);
    fireEvent.click(within(modal).getByTestId("import-chart-indicators"));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([
      { type: "boll", params: [20, 2] },
      { type: "rsi", params: [14] },
    ]);
    fireEvent.click(within(modal).getByTestId("clear-custom-indicators"));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([]);
  });
});
