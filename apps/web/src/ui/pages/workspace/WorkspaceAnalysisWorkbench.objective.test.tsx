import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WorkspaceAnalysisWorkbench } from "./WorkspaceAnalysisWorkbench";
import { workbenchProps } from "./workspace-analysis-workbench-test-helper";

describe("分析周期浮层：目标周期只读", () => {
  it("states which level TP2 reads instead of offering a control", async () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "4h" })} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    expect(within(catalog).getByText(/TP2 读 1天/)).toBeTruthy();
    expect(within(catalog).getByText(/参考 1天 \/ 1小时 \/ 15分/)).toBeTruthy();
    expect(within(catalog).queryByText("目标周期")).toBeNull();
    expect(within(catalog).queryAllByTestId(/^objective-timeframe-option-/)).toHaveLength(0);
  });

  it("says 1w only has TP1 instead of inventing an objective", async () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "1w" })} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    expect(within(catalog).getByText(/仅 TP1/)).toBeTruthy();
    expect(within(catalog).queryByText(/TP2 读/)).toBeNull();
  });
});
