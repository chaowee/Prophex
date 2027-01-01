import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ReportDataRail } from "./report-rail-sections";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { ExecutionPlans } from "@/generated/gateway-response-contracts";

const plans: ExecutionPlans = {
  selected_direction: "long",
  long_plan: {
    direction: "long",
    entry_zone: "57758.60 - 62202.58",
    entry_price_hint: "62202.58",
    stop_loss: "55905.83",
    invalidation_level: "55905.83",
    targets: ["82282.80"],
    rr: "3.19",
    grade: "C",
    status: "actionable",
    current_price: "82078.00",
    current_rr: "0.01",
    current_grade: "watch",
    plan_id: null,
    setup: null,
    target_refs: [],
    selected_target: null,
    trigger_price: null,
    trigger_state: null,
    current_pricing_state: null,
    structure_penalty: null,
    rationale: null,
    watch_only_reason: null,
  },
  short_plan: {
    direction: "short",
    entry_zone: "82941.13 - 87385.10",
    entry_price_hint: "82941.13",
    stop_loss: "89237.87",
    invalidation_level: "89237.87",
    targets: ["74909.40"],
    rr: "1.28",
    grade: "C",
    status: "actionable",
    current_price: "82078.00",
    current_rr: "1.00",
    current_grade: "C",
    plan_id: null,
    setup: null,
    target_refs: [],
    selected_target: null,
    trigger_price: null,
    trigger_state: null,
    current_pricing_state: null,
    structure_penalty: null,
    rationale: null,
    watch_only_reason: null,
  },
  ruling_state: "actionable_selected",
  candidates: [],
  selected_plan: null,
  plan_map: null,
  resting_plan_id: null,
  resting_plan: null,
  resting_plan_map: null,
};

const signals: ReportRecordResponse["signal_events"] = [
  {
    indicator: "price_vs_ema200",
    category: "trend",
    direction: "bullish",
    strength: "moderate",
    value: "+17.73%",
    basis: "EMA200 上方",
    timeframe: "1w",
  },
  {
    indicator: "adx",
    category: "momentum",
    direction: "bullish",
    strength: "strong",
    value: "26.64",
    basis: "趋势强度中等，方向多头",
    timeframe: "1w",
  },
];

describe("ReportDataRail", () => {
  it("renders only the selected plan, the report-time grade and the self-scored quality", () => {
    render(
      <ReportDataRail
        issues={[{ type: "derived", severity: "warning", detail: "现价与参考价不同", location: null }]}
        levels={null}
        plans={plans}
        quality={{ overall: 92, dimensions: { consistency: 92 } }}
        signals={signals}
      />,
    );

    expect(screen.getByText("执行方案")).toBeTruthy();
    expect(screen.getByText(/本次选定：/).textContent).toBe("本次选定：偏多");
    expect(screen.getByText("参考价评级")).toBeTruthy();
    expect(screen.getByText("可执行·弱")).toBeTruthy();
    expect(screen.getByText("报告时")).toBeTruthy();
    expect(screen.getByText("仅观察 · RR 0.01")).toBeTruthy();
    expect(screen.getByText("57,758.60 – 62,202.58")).toBeTruthy();
    expect(screen.getByText("55,905.83")).toBeTruthy();
    expect(screen.getByText("82,282.80")).toBeTruthy();
    expect(screen.getByText("3.19")).toBeTruthy();
    // 报告只陈述选定方案；另一方向不并列，也没有“已选”pill。
    expect(screen.queryByText("偏空方案")).toBeNull();
    expect(screen.queryByText("已选")).toBeNull();
    expect(screen.getByText("评估器自评")).toBeTruthy();
    expect(screen.getByText("质量分")).toBeTruthy();
    expect(screen.getByText("92")).toBeTruthy();
    expect(screen.getByText(/警告 1 条/)).toBeTruthy();
    expect(screen.getByText("盘面读数")).toBeTruthy();
    expect(screen.getByText("技术读数")).toBeTruthy();
    expect(screen.getByText("中 · +17.73%")).toBeTruthy();
    expect(screen.getByText("强 · 26.64")).toBeTruthy();
  });

  it("renders the frozen live price with its moment when the report carries it", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={null}
        livePrice="82078.00"
        livePriceAt="2026-11-15T08:30:00Z"
        plans={plans}
        quality={null}
        signals={[]}
      />,
    );

    expect(screen.getByText("分析时现价")).toBeTruthy();
    // 同一行说出"价是哪一刻的"：冻结价 + 时刻 + 按它重算的评级。
    expect(screen.getByText(/82,078\.00/).textContent).toContain("仅观察 · RR 0.01");
    expect(screen.getByText(/82,078\.00/).textContent).toContain("2026-11-15");
  });

  it("shows the structural level only when it differs from the plan", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={{
          observation_zone: "76015 - 77720",
          invalidation_level: "55905.83",
          target_level: null,
          entry_hint: null,
          observation_zone_basis: null,
          observation_zone_role: null,
          invalidation_level_basis: null,
          invalidation_level_role: null,
          target_level_basis: null,
          target_level_role: null,
          entry_hint_basis: null,
          entry_hint_role: null,
        }}
        plans={plans}
        quality={null}
        signals={[]}
      />,
    );

    expect(screen.getByText("结构价位")).toBeTruthy();
    expect(screen.getByText("76,015.00 – 77,720.00")).toBeTruthy();
    // 失效位与方案止损同值，不再重复一次。
    expect(screen.queryByText("失效位")).toBeNull();
    expect(screen.getAllByText("55,905.83")).toHaveLength(1);
  });

  it("does not repeat the plan's levels when the basis names the plan", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={{
          observation_zone: "57758.60 - 62202.58",
          invalidation_level: "55905.83",
          observation_zone_basis: "execution_plan.entry_zone",
          invalidation_level_basis: "execution_plan.invalidation_level",
          target_level: null,
          entry_hint: null,
          observation_zone_role: null,
          invalidation_level_role: null,
          target_level_basis: null,
          target_level_role: null,
          entry_hint_basis: null,
          entry_hint_role: null,
        }}
        plans={plans}
        quality={null}
        signals={[]}
      />,
    );

    expect(screen.queryByText("结构价位")).toBeNull();
    expect(screen.queryByText("观察区")).toBeNull();
    expect(screen.getAllByText("57,758.60 – 62,202.58")).toHaveLength(1);
    expect(screen.getAllByText("55,905.83")).toHaveLength(1);
  });

  it("names the selected plan setup, the watch reason and the wide ladder without inventing a conditional rr", () => {
    const conditional: ExecutionPlans = {
      selected_direction: "long",
      long_plan: {
        direction: "long",
        plan_id: "long_trend",
        setup: "trend_continuation",
        entry_zone: "79178.60 - 80192.33",
        entry_price_hint: "80192.33",
        stop_loss: "74301.16",
        invalidation_level: "74301.16",
        targets: ["99860.80", "97932.10", "84875.20"],
        target_refs: [
          { price: "99860.80", source: "measured_move", timeframe: "1d", note: "50-bar box" },
          {
            price: "97932.10",
            source: "wide_structure",
            timeframe: "1d",
            note: null,
          },
          {
            price: "84875.20",
            source: "range_structure",
            timeframe: "1d",
            note: null,
          },
        ],
        rr: null,
        grade: "watch",
        status: "watch_only",
        watch_only_reason: "await_breakout_retest",
        selected_target: null,
        trigger_price: null,
        trigger_state: null,
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        structure_penalty: null,
        rationale: null,
      },
      short_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      selected_plan: null,
      plan_map: null,
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    };

    render(<ReportDataRail issues={[]} levels={null} plans={conditional} quality={null} signals={[]} />);

    expect(screen.getByText(/本次选定：/).textContent).toContain("趋势承接");
    expect(screen.getByText("等待收盘越过边界，并在回抽时不收回。")).toBeTruthy();
    // 目标阶梯逐档渲染，每档带自己的来源标签。
    expect(screen.getByText(/99,860\.80/)).toBeTruthy();
    expect(screen.getByText(/97,932\.10/)).toBeTruthy();
    expect(screen.getByText(/84,875\.20/)).toBeTruthy();
    expect(screen.getByText(/箱体量度/)).toBeTruthy();
    expect(screen.getByText(/宽结构/)).toBeTruthy();
    expect(screen.getByText(/区间结构/)).toBeTruthy();
    expect(screen.getByText("--")).toBeTruthy();
    expect(screen.queryByText("偏空方案")).toBeNull();
  });

  it("shows an untriggered conditional as observation and provisional invalidation without target RR", () => {
    const conditionalMap: ExecutionPlans = {
      selected_direction: "short",
      selected_plan: "short_breakout_retest",
      short_plan: {
        direction: "short",
        plan_id: "short_breakout_retest",
        setup: "breakout_retest",
        entry_zone: "71082.00",
        entry_price_hint: "71082.00",
        stop_loss: "82652.4524",
        invalidation_level: "82652.4524",
        targets: ["66000.0000"],
        selected_target: "66000.0000",
        rr: null,
        grade: "watch",
        status: "watch_only",
        trigger_price: "70383.2476",
        trigger_state: "waiting",
        watch_only_reason: "await_breakout_retest",
        target_refs: [],
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        structure_penalty: null,
        rationale: null,
      },
      plan_map: {
        plan_id: "short_breakout_retest",
        direction: "short",
        management_timeframe: "1d",
        objective_timeframe: "1w",
        entry_price: "71082.0000",
        stop_loss: "82652.4524",
        targets: [
          {
            role: "tp1",
            price: "66000.0000",
            source: "round_number",
            timeframe: "1d",
            rr: "0.44",
            note: null,
          },
        ],
        alignment: "conflicted",
        notes: ["conditional_not_triggered", "objective_opposes_plan_direction"],
      },
      long_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    };

    render(<ReportDataRail issues={[]} levels={null} plans={conditionalMap} quality={null} signals={[]} />);

    expect(screen.getByText("观察区")).toBeTruthy();
    expect(screen.getByText("暂定失效位")).toBeTruthy();
    expect(screen.getByText(/等待收盘越过边界/)).toBeTruthy();
    // 即使载荷带着 tp1.rr，未确认成交的条件单也不在目标行印盈亏比。
    expect(screen.queryByText(/RR 0\.44/)).toBeNull();
    expect(screen.queryByText("赔率")).toBeNull();
    expect(screen.getByText(/条件单未确认成交/)).toBeTruthy();
    expect(screen.getByText(/66,000\.00/)).toBeTruthy();
  });

  it("renders TP1/TP2/runner with their own RRs and the objective conflict, without a blended weight", () => {
    const withMap: ExecutionPlans = {
      selected_direction: "long",
      selected_plan: "long_trend",
      long_plan: {
        direction: "long",
        plan_id: "long_trend",
        setup: "trend_continuation",
        entry_zone: "100 - 101",
        entry_price_hint: "101.0000",
        stop_loss: "99.4000",
        invalidation_level: "99.4000",
        targets: ["140.0000"],
        rr: "24.38",
        grade: "A",
        status: "actionable",
        target_refs: [],
        selected_target: null,
        trigger_price: null,
        trigger_state: null,
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        structure_penalty: null,
        rationale: null,
        watch_only_reason: null,
      },
      plan_map: {
        plan_id: "long_trend",
        direction: "long",
        management_timeframe: "4h",
        objective_timeframe: "1d",
        entry_price: "101.0000",
        stop_loss: "99.4000",
        targets: [
          {
            role: "tp1",
            price: "110.0000",
            source: "range_structure",
            timeframe: "4h",
            rr: "5.00",
            note: null,
          },
          {
            role: "tp2",
            price: "120.0000",
            source: "reference_timeframe",
            timeframe: "1d",
            rr: "11.88",
            note: null,
          },
          {
            role: "runner",
            price: "140.0000",
            source: "wide_structure",
            timeframe: "4h",
            rr: "24.38",
            note: null,
          },
        ],
        alignment: "conflicted",
        notes: ["objective_opposes_plan_direction"],
      },
      short_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    };

    render(<ReportDataRail issues={[]} levels={null} plans={withMap} quality={null} signals={[]} />);

    expect(screen.getByText("TP1")).toBeTruthy();
    expect(screen.getByText(/110\.00/)).toBeTruthy();
    expect(screen.getByText("TP2")).toBeTruthy();
    expect(screen.getByText(/120\.00/)).toBeTruthy();
    expect(screen.getByText("延伸")).toBeTruthy();
    expect(screen.getByText(/140\.00/)).toBeTruthy();
    // 目标周期反向照给 TP2，但必须标注；这是风险读数，不是门槛。
    expect(screen.getByText(/目标周期反向/)).toBeTruthy();
    expect(screen.getByText(/TP2 照给/)).toBeTruthy();
    // 不再有一个把三档揉在一起的"盈亏比"行，也没有预设分批比例。
    expect(screen.queryByText("盈亏比")).toBeNull();
  });

  it("shows the segment box one measure per row and the reference side as its own group", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={null}
        plans={plans}
        quality={null}
        segment={{
          timeframe: "1d",
          box: { window: 20, lower: "100.0000", upper: "110.0000", width_atr: "5.00", touches: 3 },
          location: "above",
          departure: {
            direction: "long",
            bars: 1,
            atr_multiple: "1.00",
            extreme: "112.0000",
            close_beyond: true,
            retest: "held",
            retest_bars: 0,
          },
          reference_positions: [{ timeframe: "1w", location: "above" }],
          poc_wall_price: null,
          vah_price: null,
          val_price: null,
          high_volume_zones: [],
          low_volume_zones: [],
          notes: [],
        }}
        signals={[]}
      />,
    );

    expect(screen.getByText("盘面读数")).toBeTruthy();
    expect(screen.getByText("箱体结构")).toBeTruthy();
    expect(screen.getByText("100.00 – 110.00")).toBeTruthy();
    expect(screen.getByText("5.00 ATR")).toBeTruthy();
    expect(screen.getByText("3 次")).toBeTruthy();
    // 位置行与参考周期行都说“箱外上方”，这是两个坐标，不是重复。
    expect(screen.getAllByText("箱外上方")).toHaveLength(2);
    expect(screen.getByText("偏多 · 1 根前")).toBeTruthy();
    expect(screen.getByText("1.00 ATR · 仍在箱外")).toBeTruthy();
    expect(screen.getByText("回抽")).toBeTruthy();
    expect(screen.getByText("守住 · 0 根前")).toBeTruthy();
    expect(screen.getByText("参考周期位置")).toBeTruthy();
    expect(screen.getByText("1周")).toBeTruthy();
  });

  it("shows the higher and lower timeframe readings as a three-column table and omits an absent side", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={null}
        plans={null}
        quality={null}
        signals={[]}
        timeframeAlignment={{
          higher: {
            alignment: "aligned_bullish",
            score: 1,
            detail: [{ timeframe: "1w", side: "higher", ema_topology: "bullish", alignment_vs_main: "aligned" }],
          },
          lower: {
            alignment: "insufficient",
            score: null,
            detail: [],
          },
        }}
      />,
    );

    expect(screen.getByText("盘面读数")).toBeTruthy();
    expect(screen.getByText("多周期读数")).toBeTruthy();
    expect(screen.getByText("周期")).toBeTruthy();
    expect(screen.getByText("EMA 排列")).toBeTruthy();
    expect(screen.getByText("相对主周期")).toBeTruthy();
    expect(screen.getByText("高周期背景 · 一致偏多")).toBeTruthy();
    expect(screen.getByText("1周")).toBeTruthy();
    expect(screen.getByText("多头")).toBeTruthy();
    expect(screen.getByText("同向")).toBeTruthy();
    expect(screen.queryByText("低周期时机")).toBeNull();
  });

  it("draws no card at all on a report without data", () => {
    render(<ReportDataRail issues={[]} levels={null} plans={null} quality={null} signals={[]} />);

    expect(screen.queryByText("执行方案")).toBeNull();
    expect(screen.queryByText("关键价位")).toBeNull();
    expect(screen.queryByText("盘面读数")).toBeNull();
    expect(screen.queryByText("质量与边界")).toBeNull();
  });

  it("marks the exactly selected plan in the candidate menu and keeps the selected target", () => {
    const withMenu: ExecutionPlans = {
      selected_direction: "long",
      selected_plan: "long_breakout_retest",
      long_plan: {
        direction: "long",
        plan_id: "long_breakout_retest",
        setup: "breakout_retest",
        entry_zone: "88282.80",
        entry_price_hint: "88282.80",
        stop_loss: "77932.10",
        invalidation_level: "77932.10",
        targets: ["99860.80", "102000"],
        selected_target: "99860.80",
        rr: null,
        grade: "watch",
        status: "watch_only",
        trigger_price: "88282.80",
        trigger_state: "waiting",
        target_refs: [],
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        structure_penalty: null,
        rationale: null,
        watch_only_reason: null,
      },
      candidates: [
        {
          direction: "long",
          plan_id: "long_range",
          setup: "range_reversion",
          entry_zone: "79178.60 - 80192.33",
          entry_price_hint: "80192.33",
          stop_loss: "78570.36",
          invalidation_level: "78570.36",
          targets: ["83861.47"],
          rr: "1.45",
          grade: "B",
          status: "actionable",
          target_refs: [],
          selected_target: null,
          trigger_price: null,
          trigger_state: null,
          current_price: null,
          current_rr: null,
          current_grade: null,
          current_pricing_state: null,
          structure_penalty: null,
          rationale: null,
          watch_only_reason: null,
        },
        {
          direction: "long",
          plan_id: "long_breakout_retest",
          setup: "breakout_retest",
          entry_zone: "88282.80",
          entry_price_hint: "88282.80",
          stop_loss: "77932.10",
          invalidation_level: "77932.10",
          targets: ["99860.80"],
          rr: null,
          grade: "watch",
          status: "watch_only",
          trigger_state: "waiting",
          target_refs: [],
          selected_target: null,
          trigger_price: null,
          current_price: null,
          current_rr: null,
          current_grade: null,
          current_pricing_state: null,
          structure_penalty: null,
          rationale: null,
          watch_only_reason: null,
        },
      ],
      short_plan: null,
      ruling_state: "actionable_selected",
      plan_map: null,
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    };

    render(<ReportDataRail issues={[]} levels={null} plans={withMenu} quality={null} signals={[]} />);

    expect(screen.getByText(/本次选定：/).textContent).toContain("突破回抽");
    expect(screen.getAllByText(/等待触发/).length).toBeGreaterThan(0);
    expect(screen.getByText("99,860.80", { selector: "strong" })).toBeTruthy();
    expect(screen.getByText("方案菜单（2）")).toBeTruthy();
    expect(screen.getAllByText(/系统选定/).length).toBeGreaterThan(0);
    expect(screen.queryByText("已选")).toBeNull();
  });

  it("leaves sentiment signals to the sentiment chart", () => {
    render(
      <ReportDataRail
        issues={[]}
        levels={null}
        plans={null}
        quality={null}
        signals={[
          ...signals,
          {
            indicator: "funding_rate",
            category: "sentiment",
            direction: "bullish",
            strength: "weak",
            value: "0.0001",
            basis: "资金费率=0.0001（多头付费）",
            timeframe: "1d",
          },
        ]}
      />,
    );

    expect(screen.getByText("技术读数")).toBeTruthy();
    expect(screen.getAllByTestId("report-signal-meter")).toHaveLength(2);
    expect(screen.queryByText("资金费率")).toBeNull();
  });
});
