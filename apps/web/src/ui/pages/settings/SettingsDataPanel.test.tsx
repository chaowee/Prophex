import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SettingsDataPanel } from "./SettingsDataPanel";
import { INSPECTORS } from "./settings-page-utils";

function renderPanel() {
  const openMarketData = vi.fn();
  const setInspector = vi.fn();
  render(<SettingsDataPanel openMarketData={openMarketData} setInspector={setInspector} />);
  return { openMarketData, setInspector };
}

describe("SettingsDataPanel", () => {
  it("offers the market data coverage/download entry", () => {
    const { openMarketData } = renderPanel();

    expect(screen.getByText("Binance")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "检查与下载" }));
    expect(openMarketData).toHaveBeenCalledTimes(1);
  });

  it("keeps data destinations as read-only facts and opens their inspectors", () => {
    const { setInspector } = renderPanel();

    expect(screen.getByText("本机 SQLite")).toBeTruthy();

    const keyRow = screen.getByText("密钥存储").closest(".settings-action-row");
    fireEvent.click(within(keyRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(setInspector).toHaveBeenLastCalledWith(INSPECTORS.key);

    const dataRow = screen.getByText("发送给模型的内容").closest(".settings-action-row");
    fireEvent.click(within(dataRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(setInspector).toHaveBeenLastCalledWith(INSPECTORS.data);
  });
});
