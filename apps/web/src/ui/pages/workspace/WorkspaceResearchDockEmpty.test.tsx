import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WorkspaceResearchDockEmpty } from "./WorkspaceResearchDockEmpty";

describe("WorkspaceResearchDockEmpty", () => {
  it("keeps all four tabs and defaults to the analysis empty state", () => {
    render(<WorkspaceResearchDockEmpty />);

    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["识别", "分析", "报告", "会话"]);
    expect(screen.getByRole("tab", { name: "分析" }).getAttribute("aria-selected")).toBe("true");
    const analysis = screen.getByRole("tabpanel", { name: "分析" });
    expect(analysis.querySelector("svg")).toBeTruthy();
    expect(within(analysis).getByText("先选择交易对")).toBeTruthy();
    expect(within(analysis).getByText("选择交易对后可启动分析。")).toBeTruthy();
    expect(within(analysis).getByText("从左侧选择交易对")).toBeTruthy();
    expect(screen.queryByText("开始分析")).toBeNull();
  });

  it("switches each tab to its own empty state without mounting real panels", () => {
    render(<WorkspaceResearchDockEmpty />);

    const analysis = screen.getByRole("tabpanel", { name: "分析" });
    expect(within(analysis).getByText("选择交易对后可启动分析。")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "报告" }));
    const report = screen.getByRole("tabpanel", { name: "报告" });
    expect(report.querySelector("svg")).toBeTruthy();
    expect(within(report).getByText("报告按交易对归档。")).toBeTruthy();
    expect(screen.queryByText("还没有选中的报告。")).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "会话" }));
    const chat = screen.getByRole("tabpanel", { name: "会话" });
    expect(within(chat).getByText("选择交易对后可打开工作台会话。")).toBeTruthy();
    expect(screen.queryByText("会话在右侧面板中打开。")).toBeNull();

    fireEvent.click(screen.getByRole("tab", { name: "识别" }));
    const recognition = screen.getByRole("tabpanel", { name: "识别" });
    expect(within(recognition).getByText("先选择交易对")).toBeTruthy();
    expect(within(recognition).getByText("选择交易对后可扫描当前周期的趋势、支阻与经典形态。")).toBeTruthy();
  });

  it("never expands to the chat width without a symbol", () => {
    render(<WorkspaceResearchDockEmpty />);

    fireEvent.click(screen.getByRole("tab", { name: "会话" }));

    const dock = screen.getByLabelText("研究坞");
    expect(dock.className).not.toContain("workspace-research-dock--chat");
    expect(dock.querySelector(".workspace-research-dock__body")?.className).not.toContain(
      "workspace-research-dock__body--chat",
    );
  });
});
