import { createRef } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import * as alertsClient from "@/ui/lib/alerts-client";
import { UiLanguageProvider } from "@/ui/lib/i18n/ui-language";

import { ChartAlertPopover, ChartAlertTrigger } from "./chart-alert-popover";
import { ChartAssetToolbar } from "./chart-panel-overlays";
import type { ChartAsset } from "./chart-types";

afterEach(() => {
  cleanup();
  alertsClient.resetPriceAlertsStoreForTests();
  vi.restoreAllMocks();
});

describe("ChartAlertPopover & ChartAlertTrigger", () => {
  it("优先展示未读触发提醒计数，支持手动创建、标为已读与重新设防", async () => {
    alertsClient.setPriceAlertsInStore([
      {
        alert_id: "alt_offline_1",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "manual",
        label: "关键位 68000",
        trigger_mode: "touch",
        condition: "cross_any",
        price_low: "68000",
        price_high: "68000",
        status: "triggered_offline",
        acknowledged: false,
        triggered_price: "68200",
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T01:00:00Z",
      },
    ]);

    const createSpy = vi.spyOn(alertsClient, "createPriceAlert").mockImplementation(async (payload) => {
      const item: PriceAlertItem = {
        alert_id: "alt_new",
        symbol: payload.symbol,
        timeframe: payload.timeframe ?? "1h",
        source_kind: "manual",
        label: payload.label,
        trigger_mode: payload.trigger_mode ?? "touch",
        condition: "cross_any",
        price_low: payload.price_low,
        price_high: payload.price_low,
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T02:00:00Z",
        updated_at: "2026-08-10T02:00:00Z",
      };
      alertsClient.upsertPriceAlertInStore(item);
      return item;
    });

    const triggerRef = createRef<HTMLButtonElement>();
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ChartAlertTrigger open={true} onToggle={() => undefined} ref={triggerRef} />
        <ChartAlertPopover
          assets={[]}
          onDismiss={() => undefined}
          onLocateAsset={() => undefined}
          symbol="BTCUSDT"
          timeframe="1h"
          triggerRef={triggerRef}
        />
      </UiLanguageProvider>,
    );

    expect(screen.getByTestId("alert-menu-trigger").textContent).toContain("提醒 1");
    expect(screen.getByText("离线已越界")).toBeTruthy();
    const ackAllButton = screen.getByRole("button", { name: "全部已读" });
    const muteButton = screen.getByRole("button", { name: "静音提醒提示音" });
    expect(ackAllButton.className).toContain("rounded-pill");
    expect(ackAllButton.className).not.toContain("chart-panel__layer-icon-btn");
    expect(muteButton.className).toContain("chart-panel__layer-icon-btn");

    fireEvent.change(screen.getByTestId("alert-manual-price-input"), { target: { value: "70500" } });
    fireEvent.click(screen.getByTestId("alert-manual-submit"));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          symbol: "BTCUSDT",
          price_low: "70500",
          trigger_mode: "touch",
        }),
      );
    });
    expect(screen.getByText("BTCUSDT · 价位 70500")).toBeTruthy();
  });

  it("断流或行情源降级时诚实显示「待行情恢复」，并支持按图层/报告清理提醒缓存", () => {
    alertsClient.setPriceAlertsInStore([
      {
        alert_id: "alt_asset_1",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "canvas_asset",
        asset_id: "asset_line_1",
        label: "水平线 70000",
        trigger_mode: "touch",
        condition: "cross_any",
        price_low: "70000",
        price_high: "70000",
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T00:00:00Z",
      },
      {
        alert_id: "alt_report_1",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "report_plan",
        report_id: "rpt_del_1",
        label: "方案入场区",
        trigger_mode: "touch",
        condition: "enter_zone",
        price_low: "68000",
        price_high: "68500",
        status: "armed",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T00:00:00Z",
      },
    ]);

    const triggerRef = createRef<HTMLButtonElement>();
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ChartAlertPopover
          assets={[]}
          monitoringDegraded
          onDismiss={() => undefined}
          onLocateAsset={() => undefined}
          symbol="BTCUSDT"
          timeframe="1h"
          triggerRef={triggerRef}
        />
      </UiLanguageProvider>,
    );

    expect(screen.getByTestId("alert-monitoring-degraded-note")).toBeTruthy();
    expect(screen.getAllByText("待行情恢复")).toHaveLength(2);
    expect(screen.queryByText("监控中")).toBeNull();

    act(() => {
      alertsClient.removeAlertsByAssetIdsInStore(["asset_line_1"]);
    });
    expect(screen.queryByText("BTCUSDT · 水平线 70000")).toBeNull();

    act(() => {
      alertsClient.removeAlertsByReportIdInStore("rpt_del_1");
    });
    expect(screen.queryByText("BTCUSDT · 方案入场区")).toBeNull();
  });

  it("画布图层浮动工具条为周期限制与锁定按钮标注 aria-pressed", () => {
    const asset: ChartAsset = {
      asset_id: "asset_lock_1",
      symbol: "BTCUSDT",
      kind: "horizontal_line",
      anchors: [{ time: null, price: "70000" }],
      style: { locked: true },
      visibility_mode: "timeframe_restricted",
      visibility_timeframes: ["15m", "1h"],
      created_at: "2026-08-10T00:00:00Z",
      updated_at: "2026-08-10T00:00:00Z",
    };

    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ChartAssetToolbar
          alertArmed
          anchor={{ x: 120, y: 80 }}
          asset={asset}
          onDelete={() => undefined}
          onDuplicate={() => undefined}
          onOpenEditor={() => undefined}
          onToggleAlert={() => undefined}
          onToggleLock={() => undefined}
          onToggleTimeframeScope={() => undefined}
          saveState={null}
        />
      </UiLanguageProvider>,
    );

    expect(screen.getByRole("button", { name: "解锁图层" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "切回全周期可见" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByTestId("object-toolbar-alert").getAttribute("aria-pressed")).toBe("true");
  });

  it("暂停态提醒显示「已暂停」与重新启用按钮，不可点击行不渲染死按钮，错误文案带 role=alert", async () => {
    alertsClient.setPriceAlertsInStore([
      {
        alert_id: "alt_paused_1",
        symbol: "BTCUSDT",
        timeframe: "1h",
        source_kind: "canvas_asset",
        asset_id: "missing_asset",
        label: "撤销恢复水平线",
        trigger_mode: "touch",
        condition: "cross_any",
        price_low: "69500",
        price_high: "69500",
        status: "paused",
        acknowledged: false,
        created_at: "2026-08-10T00:00:00Z",
        updated_at: "2026-08-10T01:00:00Z",
      },
    ]);
    const rearmSpy = vi.spyOn(alertsClient, "rearmPriceAlert").mockResolvedValue({
      alert_id: "alt_paused_1",
      symbol: "BTCUSDT",
      timeframe: "1h",
      source_kind: "canvas_asset",
      asset_id: "missing_asset",
      label: "撤销恢复水平线",
      trigger_mode: "touch",
      condition: "cross_any",
      price_low: "69500",
      price_high: "69500",
      status: "armed",
      acknowledged: false,
      created_at: "2026-08-10T00:00:00Z",
      updated_at: "2026-08-10T02:00:00Z",
    });

    const triggerRef = createRef<HTMLButtonElement>();
    render(
      <UiLanguageProvider initialLanguage="zh-CN">
        <ChartAlertPopover
          assets={[]}
          onDismiss={() => undefined}
          onLocateAsset={() => undefined}
          symbol="BTCUSDT"
          timeframe="1h"
          triggerRef={triggerRef}
        />
      </UiLanguageProvider>,
    );

    expect(screen.getByText("已暂停")).toBeTruthy();
    // 无关联可见图层且非未读时，不渲染无动作的按钮容器
    expect(screen.getByText("BTCUSDT · 撤销恢复水平线").closest("button")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "重新启用提醒" }));
    await waitFor(() => {
      expect(rearmSpy).toHaveBeenCalledWith("alt_paused_1");
    });

    fireEvent.change(screen.getByTestId("alert-manual-price-input"), { target: { value: "-5" } });
    fireEvent.click(screen.getByTestId("alert-manual-submit"));
    expect(screen.getByRole("alert").textContent).toContain("价格无效");
  });
});
