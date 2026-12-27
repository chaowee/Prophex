import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ loadSettings: vi.fn() }));

vi.mock("@/ui/domains/settings/settings-client", () => ({ loadSettings: mocks.loadSettings }));

import { usePositionProfile } from "./use-position-profile";

describe("usePositionProfile", () => {
  beforeEach(() => {
    mocks.loadSettings.mockReset();
    mocks.loadSettings.mockResolvedValue({
      trading_profile: { risk_per_trade_percent: "2.5" },
      capabilities: {},
    });
  });

  it("prefills the saved default risk and derives empty/valid/invalid from both inputs", async () => {
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));

    expect(result.current.position.riskPerTrade).toBe("2.5");
    expect(result.current.position.state).toBe("empty");
    expect(result.current.position.enabled).toBe(false);

    act(() => result.current.position.setAccountCapital("10,000"));
    expect(result.current.position.accountCapital).toBe("10000");
    expect(result.current.position.state).toBe("valid");
    expect(result.current.position.enabled).toBe(true);

    act(() => result.current.position.setRiskPerTrade("0"));
    expect(result.current.position.state).toBe("invalid");

    act(() => result.current.position.setRiskPerTrade("150"));
    expect(result.current.position.state).toBe("invalid");

    act(() => result.current.position.setRiskPerTrade("5"));
    expect(result.current.position.state).toBe("valid");

    act(() => result.current.position.setAccountCapital("0"));
    expect(result.current.position.state).toBe("invalid");

    act(() => result.current.position.setAccountCapital("abc"));
    expect(result.current.position.accountCapital).toBe("");
    expect(result.current.position.state).toBe("empty");
  });

  it("clears the capital without touching the per-run risk", async () => {
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));

    act(() => result.current.position.setAccountCapital("10000"));
    act(() => result.current.position.setRiskPerTrade("1.5"));
    act(() => result.current.position.clear());

    expect(result.current.position.accountCapital).toBe("");
    expect(result.current.position.riskPerTrade).toBe("1.5");
    expect(result.current.position.state).toBe("empty");
  });

  it("falls back to 5% and says so when the saved default cannot be read", async () => {
    mocks.loadSettings.mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => usePositionProfile());

    await waitFor(() => expect(result.current.position.riskDefaultMissing).toBe(true));
    expect(result.current.position.riskPerTrade).toBe("5");

    act(() => result.current.position.setAccountCapital("10000"));
    expect(result.current.position.state).toBe("valid");
  });

  it("re-reads the saved default after the settings page saves", async () => {
    mocks.loadSettings
      .mockResolvedValueOnce({ trading_profile: { risk_per_trade_percent: "5" }, capabilities: {} })
      .mockResolvedValueOnce({ trading_profile: { risk_per_trade_percent: "2.5" }, capabilities: {} });
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("5"));

    act(() => {
      window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: {} } }));
    });

    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));
    expect(result.current.position.riskPerTrade).toBe("2.5");
  });

  it("keeps a per-run risk edit when the saved default changes", async () => {
    mocks.loadSettings
      .mockResolvedValueOnce({ trading_profile: { risk_per_trade_percent: "5" }, capabilities: {} })
      .mockResolvedValueOnce({ trading_profile: { risk_per_trade_percent: "2.5" }, capabilities: {} });
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("5"));
    act(() => result.current.position.setRiskPerTrade("7"));

    act(() => {
      window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: {} } }));
    });

    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));
    expect(result.current.position.riskPerTrade).toBe("7");
  });

  it("clears the missing-default notice when a later settings read succeeds", async () => {
    mocks.loadSettings
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ trading_profile: { risk_per_trade_percent: "3" }, capabilities: {} });
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.riskDefaultMissing).toBe(true));

    act(() => {
      window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: {} } }));
    });

    await waitFor(() => expect(result.current.position.riskDefaultMissing).toBe(false));
    expect(result.current.position.defaultRisk).toBe("3");
  });

  it("does not overwrite a risk the user already edited before the default arrived", async () => {
    let resolve!: (value: unknown) => void;
    mocks.loadSettings.mockReturnValue(
      new Promise((done) => {
        resolve = done;
      }),
    );
    const { result } = renderHook(() => usePositionProfile());

    act(() => result.current.position.setRiskPerTrade("7"));
    act(() => resolve({ trading_profile: { risk_per_trade_percent: "2.5" }, capabilities: {} }));

    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));
    expect(result.current.position.riskPerTrade).toBe("7");
  });

  it("rejects malformed multi-dot decimals and restores default risk when clearing an invalid draft", async () => {
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));

    act(() => result.current.position.setAccountCapital("100.5.2"));
    expect(result.current.position.state).toBe("invalid");

    act(() => result.current.position.setAccountCapital("1000"));
    act(() => result.current.position.setRiskPerTrade("1.2.3"));
    expect(result.current.position.state).toBe("invalid");

    act(() => result.current.position.clear());
    expect(result.current.position.accountCapital).toBe("");
    expect(result.current.position.riskPerTrade).toBe("2.5");
    expect(result.current.position.state).toBe("empty");
  });

  it("validates riskPerTrade in (0, 100] even when accountCapital is empty", async () => {
    const { result } = renderHook(() => usePositionProfile());
    await waitFor(() => expect(result.current.position.defaultRisk).toBe("2.5"));
    expect(result.current.position.riskNumber).toBe(2.5);

    act(() => result.current.position.setRiskPerTrade("0"));
    expect(result.current.position.accountCapital).toBe("");
    expect(result.current.position.state).toBe("invalid");
    expect(result.current.position.riskNumber).toBeNull();

    act(() => result.current.position.setRiskPerTrade("101"));
    expect(result.current.position.state).toBe("invalid");
    expect(result.current.position.riskNumber).toBeNull();

    act(() => result.current.position.setRiskPerTrade(""));
    expect(result.current.position.state).toBe("invalid");
    expect(result.current.position.riskNumber).toBeNull();

    act(() => result.current.position.setRiskPerTrade("1.75"));
    expect(result.current.position.state).toBe("empty");
    expect(result.current.position.riskNumber).toBe(1.75);
  });
});
