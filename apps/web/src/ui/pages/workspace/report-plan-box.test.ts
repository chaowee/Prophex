import { describe, expect, it } from "vitest";

import "@/ui/testing/preload-en-copy";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import {
  planBoxSuggestionsFromReport,
  reportLevelPreviewSuggestions,
  reportPreviewSide,
  resolveExecutionRulingState,
} from "./report-plan-box";

function report(overrides: Partial<ReportRecordResponse> = {}): ReportRecordResponse {
  return {
    report_id: "rpt_1",
    task_id: "task_1",
    symbol: "BTCUSDT",
    status: "completed",
    output_language: "zh-CN",
    created_at: "2026-07-19T00:00:00Z",
    updated_at: "2026-07-19T00:05:00Z",
    document_no: null,
    content_scope: null,
    summary: null,
    digest: null,
    structured_levels: null,
    price_ladder: [],
    signal_events: [],
    persona_views: [],
    sentiment_states: null,
    segment_context: null,
    timeframe_alignment: null,
    position_result: null,
    quality_score: null,
    quality_issues: [],
    data_quality: null,
    derivatives_context: null,
    reference: null,
    partial_reason: null,
    failed_stage: null,
    degraded_stages: [],
    provenance: null,
    live_price: null,
    live_price_at: null,
    older_report_id: null,
    newer_report_id: null,
    strategic_anchor_id: null,
    strategic_anchor_title: null,
    strategic_anchor_bias: null,
    strategic_tension: null,
    user_decision: null,
    execution_plans: {
      selected_direction: "long",
      selected_plan: "long_trend",
      long_plan: {
        direction: "long",
        plan_id: "long_trend",
        setup: null,
        entry_zone: "100 - 101",
        entry_price_hint: "101",
        stop_loss: "95",
        invalidation_level: "95",
        targets: ["120", "130"],
        target_refs: [],
        selected_target: "120",
        rr: "3",
        grade: "B",
        status: "actionable",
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
      short_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      plan_map: null,
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    },
    ...overrides,
  };
}

function conditionalReport({
  triggerState = "waiting",
  notes = [],
}: {
  triggerState?: "waiting" | "triggered";
  notes?: string[];
} = {}): ReportRecordResponse {
  return report({
    execution_plans: {
      selected_direction: "short",
      selected_plan: "short_breakout_retest",
      short_plan: {
        direction: "short",
        plan_id: "short_breakout_retest",
        setup: "breakout_retest",
        entry_zone: "110",
        entry_price_hint: "110",
        stop_loss: "120",
        invalidation_level: "120",
        targets: ["100"],
        rr: null,
        grade: "watch",
        status: "watch_only",
        trigger_price: "108",
        trigger_state: triggerState,
        watch_only_reason: "await_breakout_retest",
        target_refs: [],
        selected_target: null,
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
        entry_price: "110",
        stop_loss: "120",
        targets: [
          {
            role: "tp1",
            price: "100",
            source: "range_structure",
            timeframe: "1d",
            rr: "0.50",
            note: null,
          },
        ],
        alignment: "unknown",
        notes,
        objective_timeframe: null,
      },
      long_plan: null,
      ruling_state: "actionable_selected",
      candidates: [],
      resting_plan_id: null,
      resting_plan: null,
      resting_plan_map: null,
    },
  });
}

describe("reportPreviewSide", () => {
  it("lets the report conclusion win over the selected plan side", () => {
    const value = report({
      summary: {
        direction: "short",
        confidence: "70%",
        thesis: "",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });

    expect(reportPreviewSide(value)).toBe("short");
  });

  it("treats 观察/neutral as no conclusion and falls back to selected_direction", () => {
    const value = report({
      summary: {
        direction: "neutral",
        confidence: "未评估",
        thesis: "",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });

    expect(reportPreviewSide(value)).toBe("long");
  });

  it("falls back to the plan map when selected_direction is neutral", () => {
    const value = report({
      execution_plans: {
        selected_direction: "neutral",
        selected_plan: "short_range",
        plan_map: {
          plan_id: "short_range",
          direction: "short",
          management_timeframe: "4h",
          targets: [],
          alignment: "unknown",
          objective_timeframe: null,
          entry_price: null,
          stop_loss: null,
          notes: [],
        },
        long_plan: null,
        short_plan: null,
        ruling_state: "actionable_selected",
        candidates: [],
        resting_plan_id: null,
        resting_plan: null,
        resting_plan_map: null,
      },
    });

    expect(reportPreviewSide(value)).toBe("short");
  });

  it("falls back to the selected plan slot when there is no map", () => {
    const value = report({
      execution_plans: {
        selected_direction: "neutral",
        selected_plan: "short_trend",
        short_plan: {
          direction: "short",
          plan_id: "short_trend",
          entry_zone: "100 - 101",
          entry_price_hint: "101",
          targets: ["90"],
          grade: "B",
          status: "actionable",
          setup: null,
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
        long_plan: null,
        ruling_state: "actionable_selected",
        candidates: [],
        plan_map: null,
        resting_plan_id: null,
        resting_plan: null,
        resting_plan_map: null,
      },
    });

    expect(reportPreviewSide(value)).toBe("short");
  });

  it("accepts legacy Chinese direction words", () => {
    const value = report({
      summary: {
        direction: "偏空",
        confidence: "70%",
        thesis: "",
        primary_timeframe: null,
        reference_timeframes: [],
      },
    });

    expect(reportPreviewSide(value)).toBe("short");
  });

  it("returns null when there is no readable direction", () => {
    expect(reportPreviewSide(null)).toBeNull();
    expect(reportPreviewSide(report({ summary: null, execution_plans: null }))).toBeNull();
    expect(
      reportPreviewSide(
        report({
          summary: {
            direction: "观察",
            confidence: "未评估",
            thesis: "",
            primary_timeframe: null,
            reference_timeframes: [],
          },
          execution_plans: null,
        }),
      ),
    ).toBeNull();
  });
});

describe("planBoxSuggestionsFromReport", () => {
  it("uses the selected plan's entry, invalidation and selected target", () => {
    const items = planBoxSuggestionsFromReport(report());

    expect(items.map((item) => item.kind)).toEqual(["entry", "invalidation", "target"]);
    expect(items.map((item) => item.raw_value.price)).toEqual(["101", "95", "120"]);
    expect(items.every((item) => item.side === "long")).toBe(true);
    expect(items.every((item) => item.suggestion_key.startsWith("plan_box:rpt_1:long_trend:"))).toBe(true);
  });

  it("reads invalidation_level before stop_loss when an old report has both", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: "long_trend",
          long_plan: {
            direction: "long",
            plan_id: "long_trend",
            entry_zone: "100 - 101",
            entry_price_hint: "101",
            stop_loss: "90",
            invalidation_level: "95",
            targets: ["120"],
            selected_target: "120",
            rr: "3",
            grade: "B",
            status: "actionable",
            setup: null,
            target_refs: [],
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
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          plan_map: null,
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items.find((item) => item.kind === "invalidation")?.raw_value.price).toBe("95");
  });

  it("returns nothing without a selected plan or a target map", () => {
    const withoutPlan = report({
      execution_plans: {
        selected_direction: "long",
        selected_plan: null,
        long_plan: null,
        short_plan: null,
        ruling_state: "actionable_selected",
        candidates: [],
        plan_map: null,
        resting_plan_id: null,
        resting_plan: null,
        resting_plan_map: null,
      },
    });

    expect(planBoxSuggestionsFromReport(withoutPlan)).toEqual([]);
  });

  it("uses the plan map's TP1 instead of the old selected target or the first ladder rung", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: "long_trend",
          long_plan: {
            direction: "long",
            plan_id: "long_trend",
            entry_zone: "100 - 101",
            entry_price_hint: "101",
            stop_loss: "95",
            invalidation_level: "95",
            targets: ["140", "130"],
            selected_target: "130",
            rr: "4",
            grade: "B",
            status: "actionable",
            setup: null,
            target_refs: [],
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
            targets: [
              {
                role: "tp1",
                price: "110",
                source: "range_structure",
                timeframe: "4h",
                rr: "2",
                note: null,
              },
              {
                role: "tp2",
                price: "120",
                source: "reference_timeframe",
                timeframe: "1d",
                rr: "4",
                note: null,
              },
            ],
            alignment: "aligned",
            entry_price: null,
            stop_loss: null,
            notes: [],
          },
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items.find((item) => item.kind === "target")?.raw_value.price).toBe("110");
    expect(items.find((item) => item.kind === "target")?.note).toBe("TP1 110.00");
  });

  it("can draw from the map alone when the plan slot is missing", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: "long_trend",
          plan_map: {
            plan_id: "long_trend",
            direction: "long",
            management_timeframe: "4h",
            objective_timeframe: "1d",
            entry_price: "101",
            stop_loss: "95",
            targets: [
              {
                role: "tp1",
                price: "110",
                source: "range_structure",
                timeframe: "4h",
                rr: "2",
                note: null,
              },
            ],
            alignment: "aligned",
            notes: [],
          },
          long_plan: null,
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items.map((item) => item.raw_value.price)).toEqual(["101", "95", "110"]);
    expect(items.every((item) => item.side === "long")).toBe(true);
  });

  it("draws no plan box when the map has no TP1, even if the plan has a ladder target", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: "long_trend",
          long_plan: {
            direction: "long",
            plan_id: "long_trend",
            entry_zone: "100 - 101",
            entry_price_hint: "101",
            stop_loss: "95",
            invalidation_level: "95",
            targets: ["120", "130"],
            selected_target: "120",
            rr: "3",
            grade: "B",
            status: "actionable",
            setup: null,
            target_refs: [],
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
            targets: [],
            alignment: "unknown",
            notes: ["no_tp1"],
            entry_price: null,
            stop_loss: null,
          },
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items).toEqual([]);
  });

  it("draws the default plan's box from the map even when the judge did not select a plan", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: null,
          long_plan: {
            direction: "long",
            plan_id: "long_range",
            setup: "range_reversion",
            entry_zone: "100 - 101",
            entry_price_hint: "101",
            stop_loss: "95",
            invalidation_level: "95",
            targets: ["110"],
            rr: "2",
            grade: "C",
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
            plan_id: "long_range",
            direction: "long",
            management_timeframe: "4h",
            objective_timeframe: "1d",
            targets: [
              {
                role: "tp1",
                price: "110",
                source: "range_structure",
                timeframe: "4h",
                rr: "2",
                note: null,
              },
            ],
            alignment: "unknown",
            entry_price: null,
            stop_loss: null,
            notes: [],
          },
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items.map((item) => item.raw_value.price)).toEqual(["101", "95", "110"]);
    expect(items.find((item) => item.kind === "target")?.note).toBe("TP1 110.00");
  });

  it("falls back to the first target when the judge did not choose one", () => {
    const items = planBoxSuggestionsFromReport(
      report({
        execution_plans: {
          selected_direction: "long",
          selected_plan: "long_trend",
          long_plan: {
            direction: "long",
            plan_id: "long_trend",
            entry_zone: "100 - 101",
            entry_price_hint: "101",
            stop_loss: "95",
            invalidation_level: "95",
            targets: ["120", "130"],
            selected_target: null,
            rr: "3",
            grade: "B",
            status: "actionable",
            setup: null,
            target_refs: [],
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
          short_plan: null,
          ruling_state: "actionable_selected",
          candidates: [],
          plan_map: null,
          resting_plan_id: null,
          resting_plan: null,
          resting_plan_map: null,
        },
      }),
    );

    expect(items.find((item) => item.kind === "target")?.raw_value.price).toBe("120");
  });

  it("draws no plan box when the map says the conditional is not triggered", () => {
    const items = planBoxSuggestionsFromReport(conditionalReport({ notes: ["conditional_not_triggered"] }));

    expect(items).toEqual([]);
  });

  it("still draws the box for a triggered conditional", () => {
    const items = planBoxSuggestionsFromReport(conditionalReport({ triggerState: "triggered" }));

    expect(items.map((item) => item.raw_value.price)).toEqual(["110", "120", "100"]);
  });

  it("suppresses the box for an untriggered conditional setup even without plan_map notes", () => {
    const items = planBoxSuggestionsFromReport(conditionalReport({ triggerState: "waiting", notes: [] }));

    expect(items).toEqual([]);
  });

  it("falls back to selected_direction slot when both plan_map and selected_plan are null, and translates notes by language", () => {
    const legacySelectedByDirection = report({
      execution_plans: {
        selected_direction: "long",
        selected_plan: null,
        long_plan: {
          direction: "long",
          entry_zone: "100 - 101",
          entry_price_hint: "101",
          stop_loss: "95",
          invalidation_level: "95",
          targets: ["120"],
          rr: "3",
          grade: "B",
          status: "actionable",
          plan_id: null,
          setup: null,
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
        short_plan: null,
        ruling_state: "actionable_selected",
        candidates: [],
        plan_map: null,
        resting_plan_id: null,
        resting_plan: null,
        resting_plan_map: null,
      },
    });

    const items = planBoxSuggestionsFromReport(legacySelectedByDirection, "en-US");
    expect(items.map((item) => item.raw_value.price)).toEqual(["101", "95", "120"]);
    expect(items.map((item) => item.note)).toEqual(["Entry 101.00", "Invalidation 95.00", "Target 120.00"]);
  });

  it("suppresses active plan box and projects dashed observation zone + invalidation on Judge neutral resting_watch", () => {
    const restingReport = report({
      summary: {
        direction: "neutral",
        confidence: "50%",
        thesis: "现价赔率不足，置空立即执行。",
        primary_timeframe: null,
        reference_timeframes: [],
      },
      execution_plans: {
        ruling_state: "resting_watch",
        selected_direction: "neutral",
        selected_plan: null,
        resting_plan_id: "short_range",
        short_plan: {
          direction: "short",
          plan_id: "short_range",
          setup: "range_reversion",
          entry_zone: "73012.4850 - 76168.8000",
          entry_price_hint: "73012.4850",
          stop_loss: "77074.8168",
          invalidation_level: "77074.8168",
          targets: ["61956.3000"],
          rr: "2.74",
          grade: "C",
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
        candidates: [
          {
            direction: "short",
            plan_id: "short_range",
            setup: "range_reversion",
            entry_zone: "73012.4850 - 76168.8000",
            entry_price_hint: "73012.4850",
            stop_loss: "77074.8168",
            invalidation_level: "77074.8168",
            targets: ["61956.3000"],
            rr: "2.74",
            grade: "C",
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
        ],
        long_plan: null,
        plan_map: null,
        resting_plan: null,
        resting_plan_map: null,
      },
    });

    expect(resolveExecutionRulingState(restingReport.execution_plans)).toBe("resting_watch");
    expect(reportPreviewSide(restingReport)).toBeNull();
    expect(planBoxSuggestionsFromReport(restingReport)).toEqual([]);
    const dashed = reportLevelPreviewSuggestions(restingReport, "zh-CN");
    expect(dashed.map((item) => item.kind)).toEqual(["observation_zone", "invalidation"]);
    expect(dashed[0]?.note).toBe("观察区 73,012.49 – 76,168.80");
    expect(dashed[1]?.note).toBe("失效位 77,074.82");
  });
});
