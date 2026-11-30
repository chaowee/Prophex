import { createRef } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as alertsClient from "@/ui/lib/alerts-client";
import { UiLanguageProvider } from "@/ui/lib/i18n/ui-language";

import { ChartAlertPopover, ChartAlertTrigger } from "./chart-alert-popover";

afterEach(() => {
  alertsClient.resetPriceAlertsStoreForTests();
  cleanup();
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
      const item: alertsClient.PriceAlertItem = {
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
});
