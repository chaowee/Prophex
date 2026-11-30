import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import {
  clientActions as actions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./settings-page-test-harness")).marketDataActions,
}));

import { SettingsPage } from "./SettingsPage";
import { makeSettings } from "./settings-response-test-helper";

describe("SettingsPage · 默认单笔风险", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("saves an edited default risk through the full settings payload", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="system" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "系统" });

    const input = screen.getByLabelText(/默认单笔风险/);
    fireEvent.change(input, { target: { value: "2.5" } });
    fireEvent.blur(input);
    fireEvent.click(screen.getByRole("button", { name: /保存更改|保存设置/ }));

    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    expect(actions.saveSettings.mock.calls[0]?.[0].trading_profile.risk_per_trade_percent).toBe("2.5");
  });
});
