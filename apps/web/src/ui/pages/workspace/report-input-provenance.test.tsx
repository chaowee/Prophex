import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { InputProvenanceSection } from "./report-input-provenance";
import type { ReportInputProvenance } from "@/generated/gateway-response-contracts";

const provenance: ReportInputProvenance = {
  primary_timeframe: "1d",
  reference_timeframes: ["1w", "4h", "1h"],
  indicator_mode: "preset",
  indicators_used: ["EMA(20,50,144,169,200)", "VWAP(20,2)", "CVD(20)"],
  technical_input_keys: ["indicator_readings", "candle_signals"],
  chart_content: {
    total: 1,
  },
  canvas_evidence: {
    entries: [
      {
        asset_id: "a1",
        kind: "trend_line",
        readout: "geometry",
        readout_status: "ok",
        unavailable_reason: null,
        projected: false,
        time_span_collapsed: false,
        anchor_count: 2,
        note: null,
        readout_summary: "线价 105 · 距现价 1.09% · 上方",
        citations: [],
        reference_price: null,
        range_text: null,
      },
    ],
    uncited_asset_ids: ["a1"],
  },
  backgrounds: [
    {
      timeframe: "1d",
      roles: ["analysis_main"],
      as_of: "2026-10-22T00:00:00Z",
      data_source: "live",
    },
  ],
  degradations: [
    {
      stage_id: "data_gathering",
      kind: "input",
      reason: "market_derivatives_partial",
      missing_sources: 14,
      wait_ms: 60016,
      timeframe: null,
    },
    {
      stage_id: "short_round_1",
      kind: "content",
      reason: "missing_sections",
      missing_sources: 0,
      wait_ms: null,
      timeframe: null,
    },
  ],
  objective_timeframe: null,
  indicator_preset: null,
  recognized_structures: null,
  strategic_anchor_id: null,
  strategic_anchor_title: null,
  strategic_anchor_invalidated_reason: null,
};

describe("InputProvenanceSection", () => {
  it("shows which level TP2 read, and says why it is absent", () => {
    // 目标周期是推导值，不是可改的输入——溯源里要能看出这次读的是哪一档。
    const base: ReportInputProvenance = {
      primary_timeframe: "4h",
      reference_timeframes: ["1w"],
      technical_input_keys: [],
      chart_content: { total: 0 },
      backgrounds: [],
      degradations: [],
      objective_timeframe: null,
      indicator_mode: null,
      indicator_preset: null,
      indicators_used: [],
      canvas_evidence: { entries: [], uncited_asset_ids: [] },
      recognized_structures: null,
      strategic_anchor_id: null,
      strategic_anchor_title: null,
      strategic_anchor_invalidated_reason: null,
    };
    const { rerender } = render(<InputProvenanceSection provenance={{ ...base, objective_timeframe: "1d" }} />);
    const objectiveValue = () => screen.getByText("目标周期").nextElementSibling?.textContent;
    expect(objectiveValue()).toBe("1天");

    rerender(<InputProvenanceSection provenance={{ ...base, primary_timeframe: "1w", objective_timeframe: null }} />);
    expect(objectiveValue()).toBe("无（已是最高档）");

    rerender(<InputProvenanceSection provenance={base} />);
    expect(objectiveValue()).toBe("未记录");
  });

  it("renders the chart content account, background, blocks and both degradation kinds", () => {
    render(<InputProvenanceSection provenance={provenance} />);

    expect(screen.getByText("本次输入")).toBeTruthy();
    expect(screen.getByText("共 1 条 · 1 条有可用读数 · 0 条被角色引用")).toBeTruthy();
    // 报告账与弹窗同一套交易语义分组，并写一次受众摘要。
    expect(screen.getByText("1 块仅技术面 · 1 块全部角色")).toBeTruthy();
    expect(screen.getByText("流派预设")).toBeTruthy();
    expect(screen.getByText("EMA(20,50,144,169,200) · VWAP(20,2) · CVD(20)")).toBeTruthy();
    expect(screen.getByText("趋势与位置 · 1 块")).toBeTruthy();
    expect(screen.getByText("形态 · 1 块")).toBeTruthy();
    expect(screen.getByText("激活技术指标")).toBeTruthy();
    expect(screen.getByText("K 线形态")).toBeTruthy();
    expect(screen.getByText("画布输入")).toBeTruthy();
    expect(screen.getByText("趋势线")).toBeTruthy();
    expect(screen.getByText("线价 105 · 距现价 1.09% · 上方")).toBeTruthy();
    expect(screen.getByText(/衍生品数据不完整/)).toBeTruthy();
    expect(screen.getByText(/模型未给出分节，已用正文开头回退/)).toBeTruthy();
  });

  it("says there were no degradations instead of leaving the block empty", () => {
    render(<InputProvenanceSection provenance={{ ...provenance, degradations: [] }} />);

    expect(screen.getByText("本次无降级")).toBeTruthy();
  });

  it("translates input stage labels and splits composite and location-scoped degradation reasons", () => {
    render(
      <InputProvenanceSection
        provenance={{
          ...provenance,
          degradations: [
            {
              stage_id: "data_gathering",
              kind: "input",
              reason: "market_derivatives_partial",
              missing_sources: 2,
              wait_ms: 4000,
              timeframe: null,
            },
            {
              stage_id: "position",
              kind: "input",
              reason: "position_risk_missing",
              missing_sources: 0,
              wait_ms: null,
              timeframe: null,
            },
            {
              stage_id: "evaluator",
              kind: "content",
              reason: "missing_risks, invalid_key_point_evidence, unauthorized_reference:FinalReporter.digest",
              missing_sources: 0,
              wait_ms: null,
              timeframe: null,
            },
          ],
        }}
      />,
    );

    expect(screen.getByText("拉取市场快照")).toBeTruthy();
    expect(screen.queryByText("data_gathering")).toBeNull();
    expect(screen.getByText("仓位估算")).toBeTruthy();
    expect(screen.getByText(/缺少单笔风险参数，跳过仓位换算/)).toBeTruthy();
    expect(
      screen.getByText(/模型未给出风险项、论点未引用已知输入来源、引用了未授权的字段或数据（终稿报告 · 报告正文）/),
    ).toBeTruthy();
  });

  it("honestly distinguishes unrecorded, empty, and populated system-recognized structures", () => {
    const { rerender } = render(<InputProvenanceSection provenance={{ ...provenance, recognized_structures: null }} />);
    const heading = () => screen.getByText("系统识别结构");
    expect(heading().nextElementSibling?.textContent).toBe("未记录");

    rerender(<InputProvenanceSection provenance={{ ...provenance, recognized_structures: [] }} />);
    expect(screen.getByText("当前窗口未识别出高置信度形态或共振带。")).toBeTruthy();

    rerender(
      <InputProvenanceSection
        provenance={{
          ...provenance,
          recognized_structures: [
            {
              item_id: "rec_1",
              category: "classic",
              family: "double_bottom",
              direction: "bullish",
              title: "双底颈线突破",
              freshness_label: "2 根前确认",
              reference_price: "98500",
              confluence_note: "与 20 根支撑带共振",
            },
          ],
        }}
      />,
    );
    const list = screen.getByTestId("report-recognized-structures");
    expect(list.textContent).toContain("多 · 双底颈线突破");
    expect(list.textContent).toContain("参考位 98,500.00 · 2 根前确认 · 与 20 根支撑带共振");
  });
});
