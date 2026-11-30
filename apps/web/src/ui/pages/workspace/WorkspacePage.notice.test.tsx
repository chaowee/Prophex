import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MessageFact } from "@/ui/lib/gateway-client";
import { factText } from "@/ui/testing/error-fact-assertions";

import { createWorkspacePageWrapper as createTaskStatusWrapper } from "./workspace-page-test-wrapper";
import { resolveWorkspaceRequests } from "./workspace-requests-test-helper";
import type { loadMarketChart, loadMarketDetail } from "./market-client";
import type { deleteReport, loadReportDetail, loadReports } from "./report-client";
import type { cancelTask, createTask, loadActiveTask, loadTask, loadTaskEvents } from "./task-client";
import type { loadSettings } from "../settings/settings-client";

/**
 * 通知条那一格的**装配层**用例（欠的那半）。
 *
 * `workspace-notice.test.ts` 钉的是措辞优先级；这里钉的是"`WorkspacePage` 真的把两件事都递进去了"。
 * 那一行 `??` 被改回旧的写法时，纯函数那五条照样全绿——只有这一格会红。
 */
const captured = vi.hoisted(() => ({
  /** 通知槽存的是事实（字符串或对象）；断言前经 `factText` 组装成句子。 */
  notice: "__none__" as MessageFact | null | undefined,
}));

const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn<typeof loadMarketChart>(),
  loadMarketDetail: vi.fn<typeof loadMarketDetail>(),
  loadReportDetail: vi.fn<typeof loadReportDetail>(),
  loadReports: vi.fn<typeof loadReports>(),
  deleteReport: vi.fn<typeof deleteReport>().mockResolvedValue(undefined),
  loadSettings: vi.fn<typeof loadSettings>(),
  createTask: vi.fn<typeof createTask>(),
  loadActiveTask: vi.fn<typeof loadActiveTask>(),
  loadTask: vi.fn<typeof loadTask>(),
  loadTaskEvents: vi.fn<typeof loadTaskEvents>().mockResolvedValue([]),
  cancelTask: vi.fn<typeof cancelTask>(),
  loadChartAssets: vi.fn(),
  loadChartPreferences: vi.fn(),
}));

vi.mock("@/ui/patterns/chart-panel", () => ({
  ChartPanel: ({ noticeMessage }: { noticeMessage?: MessageFact | null }) => {
    captured.notice = noticeMessage;
    return <div data-testid="chart-panel" />;
  },
}));

vi.mock("./market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("./report-client", () => ({
  loadReportDetail: mocks.loadReportDetail,
  loadReports: mocks.loadReports,
  deleteReport: mocks.deleteReport,
}));

vi.mock("./task-client", () => ({
  cancelTask: mocks.cancelTask,
  createTask: mocks.createTask,
  loadActiveTask: mocks.loadActiveTask,
  loadTask: mocks.loadTask,
  loadTaskEvents: mocks.loadTaskEvents,
}));

vi.mock("../settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

vi.mock("./chart-objects-client", () => ({
  loadChartAssets: mocks.loadChartAssets,
  createChartAsset: vi.fn(),
  updateChartAsset: vi.fn(),
  deleteChartAsset: vi.fn(),
}));

vi.mock("./chart-workspace-client", () => ({
  loadChartPreferences: mocks.loadChartPreferences,
  saveChartPreference: vi.fn(),
}));

import { WorkspacePage } from "./WorkspacePage";

describe("WorkspacePage notice slot", () => {
  beforeEach(() => {
    captured.notice = "__none__";
    resolveWorkspaceRequests({
      loadMarketChart: mocks.loadMarketChart,
      loadMarketDetail: mocks.loadMarketDetail,
      loadReportDetail: mocks.loadReportDetail,
      loadReports: mocks.loadReports,
      loadActiveTask: mocks.loadActiveTask,
      loadSettings: mocks.loadSettings,
    });
    mocks.loadChartAssets.mockResolvedValue([]);
    mocks.loadChartPreferences.mockResolvedValue([]);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("hands the strip both facts when the gateway is simply down", async () => {
    // 网关不可达时的真实形状：K 线取不到 **且** 图层工作区读不到。两句同一刻成立，
    // 旧的 `??` 写法只会留下前一句——那正是"你的图层没读到"这条信息整条消失的路径。
    mocks.loadMarketChart.mockRejectedValue(new Error("offline"));
    mocks.loadChartAssets.mockRejectedValue(new Error("offline"));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    await waitFor(() => {
      const notice = factText(captured.notice);
      expect(notice).toContain("没取到");
      expect(notice).toContain("图层工作区这次没读到");
    });
  });

  it("still shows the layer sentence on its own when the chart succeeded", async () => {
    mocks.loadChartAssets.mockRejectedValue(new Error("offline"));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    await waitFor(() => {
      expect(factText(captured.notice)).toContain("图层工作区这次没读到");
    });
    expect(factText(captured.notice)).not.toContain("没取到");
  });

  it("keeps the disconnected fallback silent: it auto-retries, so no fake failure notice", async () => {
    // 断流兜底是对账（fill=false 的本地读），失败**静默**：轮询本身就是每秒一次的自动重试，
    // 摆一枚「重试」等于承诺一次没意义的点击。"这一次没读到"那句只属于**显式加载**
    // （换周期、回到最新、重试）——那些路径的失败话术另有用例钉住。
    vi.useFakeTimers();
    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(mocks.loadMarketChart).toHaveBeenCalled();

    mocks.loadMarketChart.mockRejectedValue(new Error("offline"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });

    expect(screen.queryByTestId("retry-market")).toBeNull();
  });
});
