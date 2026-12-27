import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { CanvasInputRows } from "./canvas-input";
import type { ReportCanvasEvidenceEntry } from "@/generated/gateway-response-contracts";

function entry(overrides: Partial<ReportCanvasEvidenceEntry>): ReportCanvasEvidenceEntry {
  return {
    asset_id: "a1",
    kind: "trend_line",
    readout: "geometry",
    readout_status: "ok",
    unavailable_reason: null,
    projected: false,
    time_span_collapsed: false,
    anchor_count: 2,
    note: null,
    reference_price: null,
    range_text: null,
    readout_summary: null,
    citations: [],
    ...overrides,
  };
}

describe("CanvasInputRows", () => {
  it("lists every hand-drawn asset with its readout summary and citations", () => {
    render(
      <CanvasInputRows
        entries={[
          entry({
            asset_id: "a1",
            readout_summary: "线价 105 · 距现价 1.09% · 上方",
            citations: [{ persona: "Long", via: ["structured"] }],
          }),
          entry({
            asset_id: "a2",
            kind: "text",
            readout: "none",
            anchor_count: 1,
            note: "这里是一段标注",
          }),
        ]}
      />,
    );

    expect(screen.getByText("趋势线")).toBeTruthy();
    expect(screen.getByText("2 个锚点")).toBeTruthy();
    expect(screen.getByText("线价 105 · 距现价 1.09% · 上方")).toBeTruthy();
    expect(screen.getByText("多头（声明使用）")).toBeTruthy();
    expect(screen.getByText("文本")).toBeTruthy();
    expect(screen.getByText("无几何读数")).toBeTruthy();
    expect(screen.getByText("未被角色引用")).toBeTruthy();
    expect(screen.getByText("备注：这里是一段标注")).toBeTruthy();
  });

  it("shows the status and reason once when a readout is unavailable", () => {
    render(
      <CanvasInputRows
        entries={[
          entry({
            readout_status: "unavailable",
            unavailable_reason: "segment_not_started",
          }),
        ]}
      />,
    );

    expect(screen.getByText("不可读（线段尚未开始）")).toBeTruthy();
    expect(screen.queryByText(/读数：/)).toBeNull();
  });
});
