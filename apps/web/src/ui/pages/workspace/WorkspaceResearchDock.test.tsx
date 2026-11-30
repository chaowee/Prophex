import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./WorkspaceAnalysisWorkbench", () => ({
  WorkspaceAnalysisWorkbench: () => <div data-testid="analysis-workbench" />,
}));

// 会话面板在真实组件里会拉会话列表；这个测试只钉页签/宽度契约，把它换成可观察开关的桩。
vi.mock("./chat/ChatPanel", () => ({
  ChatPanel: ({ isVisible, onClose }: { isVisible: boolean; onClose: () => void }) => (
    <div data-testid="chat-panel" data-visible={isVisible ? "true" : "false"}>
      <button type="button" onClick={onClose}>
        收起会话
      </button>
    </div>
  ),
}));

import { WorkspaceResearchDock } from "./WorkspaceResearchDock";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { readinessFor } from "./symbol-readiness-test-helper";
import { makePositionGroup } from "./trading-profile-test-fixture";

const analysisProps = {
  symbol: "BTCUSDT",
  task: null,
  readiness: readinessFor(),
  taskEvents: [],
  analysisTimeframe: "1h" as const,
  reference: undefined,
  referenceError: null,
  onRetryReference: vi.fn(),
  isStarting: false,
  isCancelling: false,
  onAnalysisTimeframeChange: vi.fn(),
  onOpenTechnicalInputs: vi.fn(),
  position: makePositionGroup(),
  onOpenHistory: vi.fn(),
  onClearHistory: vi.fn(),
  onStart: vi.fn(),
  onCancel: vi.fn(),
};

/** 一次指针点击：jsdom 没有 PointerEvent，用 MouseEvent 带上位移信息。 */
function clickAt(target: Element, start: [number, number] = [10, 10], end: [number, number] = start) {
  fireEvent(target, new MouseEvent("pointerdown", { bubbles: true, button: 0, clientX: start[0], clientY: start[1] }));
  fireEvent(target, new MouseEvent("pointerup", { bubbles: true, button: 0, clientX: end[0], clientY: end[1] }));
}

describe("WorkspaceResearchDock", () => {
  it("provides a keyboard-operable tab interface", async () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
      />,
    );
    const analysis = screen.getByRole("tab", { name: "分析" });
    const recognition = screen.getByRole("tab", { name: "识别" });
    const report = screen.getByRole("tab", { name: "报告" });
    const chat = screen.getByRole("tab", { name: "会话" });

    // 首次打开前不挂载面板；打开后右栏进入 680 档。
    expect(screen.queryByText("全局只读助手")).toBeNull();
    expect(screen.queryByTestId("chat-panel")).toBeNull();
    expect(analysis.classList.contains("is-active")).toBe(true);
    expect(analysis.getAttribute("aria-selected")).toBe("true");
    expect(analysis.getAttribute("aria-controls")).toBe("workspace-research-panel-analysis");
    expect(document.getElementById("workspace-research-panel-recognition")).toBeTruthy();
    expect(document.getElementById("workspace-research-panel-report")).toBeTruthy();
    // 报告页签的面板要能被 CSS 单独选中：报告栏的"填满/空态居中"依赖它成为确定高度的容器。
    expect(
      document
        .getElementById("workspace-research-panel-report")
        ?.classList.contains("workspace-research-dock__panel--report"),
    ).toBe(true);
    expect(
      document
        .getElementById("workspace-research-panel-analysis")
        ?.classList.contains("workspace-research-dock__panel--analysis"),
    ).toBe(true);
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe("workspace-research-tab-analysis");
    // 右栏顺序是 识别 / 分析 / 报告 / 会话——ArrowRight 从「分析」到「报告」。
    fireEvent.keyDown(analysis, { key: "ArrowRight" });
    expect(document.activeElement).toBe(report);
    expect(report.getAttribute("aria-selected")).toBe("true");
    expect(report.classList.contains("is-active")).toBe(true);
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe("workspace-research-tab-report");

    fireEvent.keyDown(report, { key: "End" });
    expect(document.activeElement).toBe(chat);
    expect(chat.getAttribute("aria-selected")).toBe("true");
    // 选中「会话」即展开右栏；收起回到进入前的「报告」页签。
    const dock = screen.getByRole("complementary", { name: "研究坞" });
    expect((await screen.findByTestId("chat-panel")).getAttribute("data-visible")).toBe("true");
    expect(dock.classList.contains("workspace-research-dock--chat")).toBe(true);
    fireEvent.click(await screen.findByRole("button", { name: "收起会话" }));
    // 面板保持挂载但隐藏；页签工作集/草稿/流不丢。
    expect(screen.getByTestId("chat-panel").getAttribute("data-visible")).toBe("false");
    expect(dock.classList.contains("workspace-research-dock--chat")).toBe(false);
    expect(report.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(report);

    fireEvent.click(chat);
    expect(screen.getByTestId("chat-panel").getAttribute("data-visible")).toBe("true");
    void recognition;
  });

  it("keeps the chat rail open while interacting with the canvas or sidebar until a tab or close action", async () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
      />,
    );
    const chat = screen.getByRole("tab", { name: "会话" });
    const analysis = screen.getByRole("tab", { name: "分析" });
    const dock = screen.getByRole("complementary", { name: "研究坞" });

    fireEvent.click(chat);
    expect(chat.getAttribute("aria-selected")).toBe("true");
    const panel = await screen.findByTestId("chat-panel");

    // 画布/侧栏上的点击或拖拽不再误收会话，允许看盘切周期与对话并行；仅点选其他页签或显式收起时收回。
    clickAt(document.body);
    clickAt(document.body, [10, 10], [80, 30]);
    expect(chat.getAttribute("aria-selected")).toBe("true");
    expect(dock.classList.contains("workspace-research-dock--chat")).toBe(true);
    expect(panel.getAttribute("data-visible")).toBe("true");

    fireEvent.click(analysis);
    expect(chat.getAttribute("aria-selected")).toBe("false");
    expect(analysis.getAttribute("aria-selected")).toBe("true");
    expect(dock.classList.contains("workspace-research-dock--chat")).toBe(false);
    expect(panel.getAttribute("data-visible")).toBe("false");
  });

  it("treats a portaled listbox (model select) as part of the chat layer", () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "会话" }));

    const listbox = document.createElement("div");
    listbox.setAttribute("role", "listbox");
    const option = document.createElement("div");
    option.setAttribute("role", "option");
    listbox.append(option);
    document.body.append(listbox);

    clickAt(option);
    expect(screen.getByRole("tab", { name: "会话" }).getAttribute("aria-selected")).toBe("true");
    listbox.remove();
  });

  it("does not collapse from outside clicks while the workbench layer is hidden", () => {
    const onActiveTabChange = vi.fn();
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
        activeTab="chat"
        isActive={false}
        onActiveTabChange={onActiveTabChange}
      />,
    );
    onActiveTabChange.mockClear();

    clickAt(document.body);
    expect(onActiveTabChange).not.toHaveBeenCalled();
  });

  it("keeps the chat panel mounted but not visible while the workbench layer is hidden", async () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
        activeTab="chat"
        isActive={false}
      />,
    );

    expect((await screen.findByTestId("chat-panel")).getAttribute("data-visible")).toBe("false");
  });

  it("selects and focuses the chat tab when a report reference is pending", async () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
        chatPendingReference="rpt_1"
      />,
    );

    const chat = screen.getByRole("tab", { name: "会话" });
    expect(chat.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(chat);
    expect((await screen.findByTestId("chat-panel")).getAttribute("data-visible")).toBe("true");
  });

  it("renders the honest empty state in the recognition tab when no scan payload is mounted yet", () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "识别" }));

    expect(screen.getByRole("heading", { level: 3, name: "暂无本地 K 线样本" })).toBeTruthy();
    expect(screen.queryByText("图层 · 0")).toBeNull();
  });

  it("keeps prior reports available in the report tab", () => {
    const onSelectReport = vi.fn();
    const reports = [
      {
        report_id: "rpt_previous",
        task_id: "task_previous",
        symbol: "BTCUSDT",
        status: "completed" as const,
        output_language: "zh-CN" as const,
        created_at: "2026-07-23T00:00:00Z",
        updated_at: "2026-07-23T01:00:00Z",
        summary: { direction: "long", confidence: "78%", thesis: "结构保持上行。" },
      },
    ];
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={reports[0]!}
        reports={reports}
        selectedReportId="rpt_previous"
        onSelectReport={onSelectReport}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "报告" }));
    expect(
      document
        .getElementById("workspace-research-panel-report")
        ?.classList.contains("workspace-research-dock__panel--report-empty"),
    ).toBe(false);
    const reportButton = screen.getByRole("button", { name: /偏多/ });
    expect(reportButton.getAttribute("aria-current")).toBe("true");
    fireEvent.click(reportButton);
    // 历史报告仍在这里列着、点了就回调——但**正文不在这张页签里**（它进整页）。
    expect(onSelectReport).toHaveBeenCalledWith("rpt_previous");
    expect(screen.queryByTestId("report-thesis")).toBeNull();
  });

  it("shows single-source plan projection, reference provenance, and separates row selection from opening full page", () => {
    const onSelectReport = vi.fn();
    const onOpenReport = vi.fn();
    const onToggleReportPreview = vi.fn();
    const older = {
      report_id: "rpt_old",
      task_id: "task_old",
      symbol: "BTCUSDT",
      status: "completed" as const,
      output_language: "zh-CN" as const,
      created_at: "2026-07-22T00:00:00Z",
      updated_at: "2026-07-22T01:00:00Z",
      summary: { direction: "long", confidence: "70%", thesis: "上一次的结论。" },
    };
    const newer = {
      ...older,
      report_id: "rpt_new",
      task_id: "task_new",
      updated_at: "2026-07-23T01:00:00Z",
      reference_report_id: "rpt_old",
      summary: { direction: "long", confidence: "78%", thesis: "结构保持上行。" },
      execution_plans: {
        ruling_state: "actionable_selected" as const,
        selected_direction: "long",
        selected_plan: "long_range",
        long_plan: {
          plan_id: "long_range",
          direction: "long",
          setup: "range_reversion",
          entry_zone: "58000 - 59000",
          entry_price_hint: "58500",
          stop_loss: "57000",
          invalidation_level: "57000",
          targets: ["62000"],
          rr: "2.33",
          grade: "B",
          status: "actionable",
        },
      },
    };
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={newer}
        reports={[newer, older]}
        selectedReportId="rpt_new"
        isReportPreviewEnabled
        onToggleReportPreview={onToggleReportPreview}
        onSelectReport={onSelectReport}
        onOpenReport={onOpenReport}
      />,
    );
    fireEvent.click(screen.getByRole("tab", { name: "报告" }));

    const source = document.querySelector(".report-projection-rail__source");
    expect(source?.textContent).toBe(`引自 ${formatTimestampOrDash(older.updated_at)}`);
    expect(screen.getByTestId("report-projection-rail").textContent).toContain("58,000.00 – 59,000.00");

    // 点击卡片行只切换选中与画布预览，不误开整页
    const olderRow = screen.getByRole("button", { name: /70%/ });
    fireEvent.click(olderRow);
    expect(onSelectReport).toHaveBeenCalledWith("rpt_old");
    expect(onOpenReport).not.toHaveBeenCalled();

    // 点击「打开」才进入整页报告
    const openButtons = screen.getAllByRole("button", { name: "打开" });
    fireEvent.click(openButtons[0]!);
    expect(onOpenReport).toHaveBeenCalledWith("rpt_new");
  });

  it("uses a concise live empty state for reports", () => {
    render(
      <WorkspaceResearchDock
        analysisProps={analysisProps}
        report={null}
        reports={[]}
        selectedReportId=""
        onSelectReport={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "报告" }));

    // 空白报告页的整面板居中依赖这个修饰类：列表为空时面板切成一格叠格。
    expect(
      document
        .getElementById("workspace-research-panel-report")
        ?.classList.contains("workspace-research-dock__panel--report-empty"),
    ).toBe(true);

    const emptyState = document.querySelector(".report-rail--empty");
    expect(emptyState?.getAttribute("aria-live")).toBe("polite");
  });
});
