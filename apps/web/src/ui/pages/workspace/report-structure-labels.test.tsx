import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import "@/ui/testing/preload-en-copy";
import { ReportDataRail } from "./report-rail-sections";
import { PersonaViewsRail } from "./report-signal-sections";
import {
  formatMissingSourceLabel,
  formatPlanStructureDowngrade,
  formatPositionWatchReason,
  formatPriceLadderHint,
  formatReportConfidence,
  formatRrTag,
} from "./report-structure-labels";
import type { ExecutionPlans } from "@/generated/gateway-response-contracts";

describe("方案结构扣分解析与筹码分布读数", () => {
  it("formats all four deterministic structure penalty reasons directly from structured contracts", () => {
    const penalty = {
      action: "downgrade" as const,
      from_grade: "A" as const,
      to_grade: "C" as const,
      reasons: [
        { kind: "stop_distance" as const, side: "too_wide" as const, atr_multiple: "3.40" },
        {
          kind: "target_inside_band" as const,
          side: "resistance" as const,
          target_price: "84500.0000",
          band_low: "84000.0000",
          band_high: "85000.0000",
        },
        { kind: "target_crosses_poc" as const, poc_price: "82150.0000" },
        {
          kind: "divergence_opposes_direction" as const,
          divergence_kind: "bullish_regular" as const,
          indicator: "macd_histogram(12, 26, 9)",
          bars_ago: 28,
        },
      ],
    };

    const zh = formatPlanStructureDowngrade(penalty, "zh-CN");
    expect(zh).toContain("结构扣分（可执行·强 → 可执行·弱）：");
    expect(zh).toContain("止损距离偏宽（3.40 ATR，结构失效点偏远）");
    expect(zh).toContain("目标 84,500.00 落入阻力带内部（84,000.00 – 85,000.00）");
    expect(zh).toContain("第一目标需穿越突出筹码峰 82,150.00");
    expect(zh).toContain("近期存在反向看涨常规背离（MACD 柱(12,26,9)，28 根前）");

    const en = formatPlanStructureDowngrade(penalty, "en-US");
    expect(en).toContain("Structure downgrade (Actionable · strong → Actionable · weak):");
    expect(en).toContain("Stop too wide (3.40 ATR; distant structural invalidation)");
    expect(en).toContain("Target 84,500.00 sits inside resistance band (84,000.00 – 85,000.00)");
    expect(en).toContain("TP1 crosses prominent POC wall at 82,150.00");
    expect(en).toContain("Recent opposing bullish regular divergence (MACD histogram(12,26,9), 28 bars ago)");
    expect(en).not.toMatch(/[\u4e00-\u9fff]/);

    expect(
      formatPlanStructureDowngrade(
        {
          action: "downgrade",
          from_grade: "A",
          to_grade: "B",
          reasons: [
            {
              kind: "divergence_opposes_direction",
              divergence_kind: "bullish_regular",
              indicator: "rsi",
              bars_ago: 1,
            },
          ],
        },
        "en-US",
      ),
    ).toContain("(RSI, 1 bar ago)");

    expect(
      formatPlanStructureDowngrade(
        {
          action: "caution",
          from_grade: "C",
          to_grade: "C",
          reasons: [{ kind: "target_crosses_poc", poc_price: "64105.9000" }],
        },
        "zh-CN",
      ),
    ).toContain("结构风险提示（维持 可执行·弱）：第一目标需穿越突出筹码峰 64,105.90");

    expect(
      formatPlanStructureDowngrade(
        {
          action: "downgrade",
          from_grade: "B",
          to_grade: "C",
          reasons: [
            {
              kind: "divergence_opposes_direction",
              divergence_kind: "bearish_regular",
              indicator: "macd_dif(12, 26, 9)",
              bars_ago: 6,
            },
          ],
        },
        "zh-CN",
      ),
    ).toContain("近期存在反向看跌常规背离（MACD 快线(12,26,9)，6 根前）");
  });

  it("renders plan structure downgrade note and volume profile zones in ReportDataRail", () => {
    const plans: ExecutionPlans = {
      selected_direction: "long",
      long_plan: {
        direction: "long",
        setup: "range_reversion",
        entry_zone: "98000 - 98500",
        entry_price_hint: "98500",
        stop_loss: "96800",
        invalidation_level: "96800",
        targets: ["102500"],
        rr: "2.35",
        grade: "B",
        status: "actionable",
        structure_penalty: {
          action: "downgrade",
          from_grade: "A",
          to_grade: "B",
          reasons: [{ kind: "target_crosses_poc", poc_price: "100400.0000" }],
        },
        rationale: "Range reversion.",
        plan_id: null,
        target_refs: [],
        selected_target: null,
        trigger_price: null,
        trigger_state: null,
        current_price: null,
        current_rr: null,
        current_grade: null,
        current_pricing_state: null,
        watch_only_reason: null,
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

    render(
      <ReportDataRail
        issues={[]}
        levels={null}
        plans={plans}
        quality={null}
        segment={{
          timeframe: "4h",
          box: { window: 20, lower: "97500", upper: "103000", width_atr: "3.20", touches: 4 },
          location: "inside",
          departure: null,
          reference_positions: [],
          poc_wall_price: "100400",
          vah_price: null,
          val_price: null,
          notes: [],
          high_volume_zones: [
            {
              range: "98000-99000",
              share_pct: 46.5,
              density_ratio: null,
            },
          ],
          low_volume_zones: [
            {
              range: "99400-100100",
              density_ratio: 0.19,
              share_pct: null,
            },
          ],
        }}
        signals={[]}
      />,
    );

    expect(screen.getByTestId("report-plan-downgrade").textContent).toContain(
      "结构扣分（可执行·强 → 可执行·中）：第一目标需穿越突出筹码峰 100,400.00",
    );
    expect(screen.getByText("筹码分布")).toBeTruthy();
    expect(screen.getByText("突出筹码峰")).toBeTruthy();
    expect(screen.getByText("100,400.00")).toBeTruthy();
    expect(screen.getByText("高量筹码簇")).toBeTruthy();
    expect(screen.getByText("98,000.00 – 99,000.00（占比 46.5%）")).toBeTruthy();
    expect(screen.getByText("流动性真空带")).toBeTruthy();
    expect(screen.getByText("99,400.00 – 100,100.00（密度 0.19）")).toBeTruthy();
  });

  it("renders Judge verdict winner, selected plan setup and distinct reasoning inside PersonaViewsRail", () => {
    render(
      <PersonaViewsRail
        plans={{
          selected_direction: "long",
          long_plan: null,
          short_plan: null,
          ruling_state: "actionable_selected",
          selected_plan: null,
          plan_map: null,
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
          candidates: [
            {
              plan_id: "long_trend_1",
              direction: "long",
              setup: "trend_continuation",
              entry_zone: "98000 - 98500",
              entry_price_hint: "98500",
              targets: ["102000"],
              grade: "B",
              status: "actionable",
              stop_loss: null,
              invalidation_level: null,
              target_refs: [],
              selected_target: null,
              rr: null,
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
          ],
        }}
        views={[
          {
            persona: "Judge",
            direction: "long",
            confidence: 0.74,
            summary_short: "多头论证占优。",
            winner: "long",
            selected_plan: "long_trend_1",
            reasoning: "多头回踩有现货主动买盘支撑，空头仅依赖单根上影线，证据权重不足。",
            key_points: [{ point: "现货溢价稳定", evidence: "derivatives_context.spot_perp_context" }],
            risks: ["跌破 96800 结构破坏"],
          },
        ]}
      />,
    );

    expect(screen.getByTestId("report-persona-verdict").textContent).toBe("裁决胜出：偏多 · 选定方案：偏多 · 趋势承接");
    expect(screen.getByTestId("report-persona-reasoning").textContent).toBe(
      "多头回踩有现货主动买盘支撑，空头仅依赖单根上影线，证据权重不足。",
    );
  });

  it("localizes box window codes, system structure hints, missing sources, confidence, R/R, and position watch reasons", () => {
    expect(formatPriceLadderHint("20B", "zh-CN")).toBe("20 根窗口");
    expect(formatPriceLadderHint("20B", "en-US")).toBe("20-bar");
    expect(formatPriceLadderHint("系统结构", "en-US")).toBe("System structure");
    expect(formatPriceLadderHint("System structure", "zh-CN")).toBe("系统结构");
    expect(formatPriceLadderHint("1d", "zh-CN")).toBe("1天");
    expect(formatPriceLadderHint("1w", "zh-CN")).toBe("1周");
    expect(formatPriceLadderHint("1w", "en-US")).toBe("1w");

    expect(formatMissingSourceLabel("funding_rate", "en-US")).toBe("Funding rate");
    expect(formatMissingSourceLabel("oi_stats_4h", "zh-CN")).toBe("持仓量(4h)");
    expect(formatMissingSourceLabel("custom_feed", "en-US")).toBe("custom_feed");

    expect(formatReportConfidence("未评估", "en-US")).toBe("Not assessed");
    expect(formatReportConfidence("Not assessed", "zh-CN")).toBe("未评估");
    expect(formatReportConfidence("78%", "en-US")).toBe("78%");

    expect(formatRrTag("2.35", "en-US")).toBe("R/R 2.35");
    expect(formatRrTag("2.35", "zh-CN")).toBe("RR 2.35");

    expect(formatPositionWatchReason("no directional bias", "en-US")).toBe(
      "No directional bias in this ruling; no suggested position size.",
    );
  });
});
