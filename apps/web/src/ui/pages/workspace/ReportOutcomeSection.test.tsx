import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/ui/testing/preload-en-copy";
import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import * as alertsClient from "@/ui/lib/alerts-client";
import { UiLanguageProvider } from "@/ui/lib/i18n/ui-language";

import { ReportOutcomeSection } from "./ReportOutcomeSection";
import { SelectedPlanBlock } from "./report-plan-block";

afterEach(() => {
  cleanup();
  alertsClient.resetPriceAlertsStoreForTests();
  vi.restoreAllMocks();
});

describe("ReportOutcomeSection & SelectedPlanBlock alerts", () => {
  it("渲染事后 K 线核验状态、达成赔率、MFE/MAE 与同根不可判诚实说明（中英双语）", () => {
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ReportOutcomeSection
          state={{
            kind: "ready",
            outcome: {
              report_id: "rpt_1",
              symbol: "BTCUSDT",
              timeframe: "1h",
              status: "tp1_hit",
              invalidation_before_entry: false,
              tp1_reached: true,
              bars_evaluated: 12,
              realized_r: "2.15",
              mfe_r: "2.40",
              mae_r: "-0.35",
              note_code: "stopped_after_tp1",
            },
          }}
        />
      </UiLanguageProvider>,
    );

    expect(screen.getByTestId("report-outcome-card").getAttribute("data-outcome-status")).toBe("tp1_hit");
    expect(screen.getByText("已达 TP1")).toBeTruthy();
    expect(screen.getByText("+2.15R")).toBeTruthy();
    expect(screen.getByText("+2.40R / -0.35R")).toBeTruthy();

    cleanup();

    render(
      <UiLanguageProvider initialLanguage="en-US">
        <ReportOutcomeSection
          state={{
            kind: "ready",
            outcome: {
              report_id: "rpt_2",
              symbol: "BTCUSDT",
              timeframe: "4h",
              status: "ambiguous_intrabar",
              invalidation_before_entry: false,
              tp1_reached: false,
              bars_evaluated: 3,
              note_code: "intrabar_stop_and_target",
            },
          }}
        />
      </UiLanguageProvider>,
    );
    expect(screen.getByText("Intrabar order ambiguous")).toBeTruthy();
  });

  it("可执行方案支持一键设防入场区与失效位本机触价提醒", async () => {
    const createSpy = vi.spyOn(alertsClient, "createPriceAlert").mockImplementation(async (payload) => {
      const created: PriceAlertItem = {
        alert_id: `alt_${payload.target_role}`,
        symbol: payload.symbol,
        timeframe: payload.timeframe ?? "1h",
        source_kind: payload.source_kind ?? "report_plan",
        report_id: payload.report_id ?? null,
        plan_id: payload.plan_id ?? null,
        target_role: payload.target_role ?? null,
        label: payload.label,
        trigger_mode: payload.trigger_mode ?? "touch",
        condition: payload.condition ?? "cross_any",
        price_low: payload.price_low,
        price_high: payload.price_high ?? payload.price_low,
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T00:00:00Z",
      };
      alertsClient.upsertPriceAlertInStore(created);
      return created;
    });

    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <SelectedPlanBlock
          levels={null}
          plans={{
            selected_direction: "long",
            selected_plan: "long_1",
            short_plan: null,
            ruling_state: "actionable_selected",
            candidates: [],
            plan_map: null,
            resting_plan_id: null,
            resting_plan: null,
            resting_plan_map: null,
            long_plan: {
              plan_id: "long_1",
              direction: "long",
              setup: "range_reversion",
              entry_zone: "60000 - 60500",
              entry_price_hint: "60250",
              invalidation_level: "59000",
              stop_loss: "59000",
              targets: ["63000"],
              rr: "2.2",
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
          }}
          reportId="rpt_plan_1"
          symbol="BTCUSDT"
          timeframe="1h"
        />
      </UiLanguageProvider>,
    );

    const btn = screen.getByTestId("arm-report-plan-alerts");
    fireEvent.click(btn);

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(2);
      expect(screen.getByText("已设防入场与失效提醒")).toBeTruthy();
      expect((btn as HTMLButtonElement).disabled).toBe(true);
    });
    expect(createSpy).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        symbol: "BTCUSDT",
        report_id: "rpt_plan_1",
        target_role: "entry",
        condition: "enter_zone",
        price_low: "60000",
        price_high: "60500",
      }),
    );
    expect(createSpy).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({
        symbol: "BTCUSDT",
        report_id: "rpt_plan_1",
        target_role: "invalidation",
        condition: "cross_down",
        price_low: "59000",
      }),
    );
    expect(screen.getByText("已设防入场与失效提醒")).toBeTruthy();
  });

  it("诚实渲染本地 K 线断档态（data_gap）并在读取失败时提供重试按钮", () => {
    const onRetry = vi.fn();
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ReportOutcomeSection onRetry={onRetry} state={{ kind: "error" }} variant="inline" />
      </UiLanguageProvider>,
    );
    expect(screen.getByText("事后路径核验这次没读到。")).toBeTruthy();
    fireEvent.click(screen.getByTestId("retry-report-outcome"));
    expect(onRetry).toHaveBeenCalledTimes(1);

    cleanup();

    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ReportOutcomeSection
          state={{
            kind: "ready",
            outcome: {
              report_id: "rpt_gap",
              symbol: "BTCUSDT",
              timeframe: "1h",
              status: "data_gap",
              invalidation_before_entry: false,
              tp1_reached: false,
              bars_evaluated: 2,
              note_code: "post_report_kline_gap",
            },
          }}
          variant="inline"
        />
      </UiLanguageProvider>,
    );
    expect(screen.getByTestId("report-outcome-card").getAttribute("data-outcome-status")).toBe("data_gap");
    expect(screen.getByText("本地 K 线断档")).toBeTruthy();
    expect(screen.getByText(/存在时间断档/)).toBeTruthy();
  });

  it("并行展示分批止盈估算参考（blended_realized_r）且保留主口径达成赔率", () => {
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ReportOutcomeSection
          state={{
            kind: "ready",
            outcome: {
              report_id: "rpt_blend",
              symbol: "BTCUSDT",
              timeframe: "1h",
              status: "tp1_hit",
              invalidation_before_entry: false,
              tp1_reached: true,
              bars_evaluated: 4,
              realized_r: "1.00",
              blended_realized_r: "0.00",
              blended_split_weights: [50, 50],
              note_code: "stopped_after_tp1",
            },
          }}
        />
      </UiLanguageProvider>,
    );
    expect(screen.getByText("+1.00R")).toBeTruthy();
    expect(screen.getByTestId("report-outcome-blended-r").textContent).toContain("0.00R");
    expect(screen.getByTestId("report-outcome-blended-r").textContent).toContain("50/50");
  });

  it("右侧观察预案设防后诚实显示观察区提醒文案而非入场提醒文案", () => {
    alertsClient.setPriceAlertsInStore([
      {
        alert_id: "alt_rest_entry",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "report_plan",
        report_id: "rpt_rest_1",
        target_role: "entry",
        label: "右侧观察区",
        trigger_mode: "touch",
        condition: "enter_zone",
        price_low: "61000",
        price_high: "61500",
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T00:00:00Z",
      },
      {
        alert_id: "alt_rest_stop",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "report_plan",
        report_id: "rpt_rest_1",
        target_role: "invalidation",
        label: "方案失效位",
        trigger_mode: "touch",
        condition: "cross_down",
        price_low: "59500",
        price_high: "59500",
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T00:00:00Z",
      },
    ]);
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <SelectedPlanBlock
          levels={null}
          plans={{
            selected_direction: "neutral",
            selected_plan: null,
            ruling_state: "resting_watch",
            long_plan: null,
            short_plan: null,
            candidates: [],
            plan_map: null,
            resting_plan_id: null,
            resting_plan_map: null,
            resting_plan: {
              plan_id: "rest_1",
              direction: "long",
              setup: "range_reversion",
              entry_zone: "61000 - 61500",
              entry_price_hint: "61250",
              invalidation_level: "59500",
              stop_loss: "59500",
              targets: ["65000"],
              rr: "2.1",
              grade: "B",
              status: "watch_only",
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
          }}
          reportId="rpt_rest_1"
          symbol="BTCUSDT"
          timeframe="1h"
        />
      </UiLanguageProvider>,
    );
    expect(screen.getByText("已设防观察区与失效提醒")).toBeTruthy();
    expect(screen.queryByText("已设防入场与失效提醒")).toBeNull();
  });
});
