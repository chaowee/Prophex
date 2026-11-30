import { render, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import { ChartPanel } from "./ChartPanel";
import { chart, data, setupChartPanelTest } from "./chart-panel-test-harness";

describe("ChartPanel right margin", () => {
  setupChartPanelTest();

  it("opens at the stored right margin and caps dragging at 80% of the plot", async () => {
    applyUiPreferencesSnapshot({ chart_right_margin: { percent: 20 } });

    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);

    await waitFor(() => expect(chart.setOffsetRightDistance).toHaveBeenCalledWith(192));
    expect(chart.setMaxOffsetRightDistance).toHaveBeenCalledWith(768);
  });
});
