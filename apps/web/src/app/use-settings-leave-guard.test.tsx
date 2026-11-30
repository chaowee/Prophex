import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AppMode } from "./app-mode";
import { useSettingsLeaveGuard } from "./use-settings-leave-guard";

function renderGuard(initialMode: AppMode = "settings") {
  const setMode = vi.fn();
  const harness = renderHook(({ mode }: { mode: AppMode }) => useSettingsLeaveGuard({ mode, setMode }), {
    initialProps: { mode: initialMode },
  });
  return { harness, setMode };
}

describe("useSettingsLeaveGuard", () => {
  it("passes a transition through while the settings page is clean", () => {
    const { harness, setMode } = renderGuard("settings");
    act(() => {
      harness.result.current.requestMode("workspace");
    });
    expect(setMode).toHaveBeenCalledWith("workspace");
    expect(harness.result.current.dialogOpen).toBe(false);
  });

  it("holds the transition and opens the dialog while the settings page is dirty", () => {
    const { harness, setMode } = renderGuard("settings");
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("workspace");
    });
    expect(setMode).not.toHaveBeenCalled();
    expect(harness.result.current.dialogOpen).toBe(true);
  });

  it("leaves for the held destination once the changes are discarded", () => {
    const { harness, setMode } = renderGuard("settings");
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("report");
    });
    act(() => {
      harness.result.current.discardAndLeave();
    });
    expect(setMode).toHaveBeenCalledWith("report");
    expect(harness.result.current.dialogOpen).toBe(false);
    // 丢弃之后「脏」已经结束：下一次切换不再被拦。
    act(() => {
      harness.result.current.requestMode("workspace");
    });
    expect(setMode).toHaveBeenLastCalledWith("workspace");
  });

  it("stays on the settings page when the dialog is dismissed", () => {
    const { harness, setMode } = renderGuard("settings");
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("workspace");
    });
    act(() => {
      harness.result.current.stay();
    });
    expect(setMode).not.toHaveBeenCalled();
    expect(harness.result.current.dialogOpen).toBe(false);
  });

  it("does not intercept transitions that start outside settings", () => {
    const { harness, setMode } = renderGuard("workspace");
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("report");
    });
    expect(setMode).toHaveBeenCalledWith("report");
    expect(harness.result.current.dialogOpen).toBe(false);
  });

  it("treats a navigation back to settings as a pass-through even when dirty", () => {
    const { harness, setMode } = renderGuard("workspace");
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("settings");
    });
    expect(setMode).toHaveBeenCalledWith("settings");
  });

  it("defers companion side effects until discardAndLeave and cancels them on stay", () => {
    const { harness, setMode } = renderGuard("settings");
    const applySymbol = vi.fn();
    act(() => {
      harness.result.current.setSettingsDirty(true);
    });
    act(() => {
      harness.result.current.requestMode("workspace", applySymbol);
    });
    expect(applySymbol).not.toHaveBeenCalled();
    act(() => {
      harness.result.current.stay();
    });
    expect(applySymbol).not.toHaveBeenCalled();

    act(() => {
      harness.result.current.requestMode("workspace", applySymbol);
    });
    act(() => {
      harness.result.current.discardAndLeave();
    });
    expect(applySymbol).toHaveBeenCalledTimes(1);
    expect(setMode).toHaveBeenCalledWith("workspace");
  });

  it("blocks navigation and refuses discardAndLeave while a settings mutation is in flight", () => {
    const { harness, setMode } = renderGuard("settings");
    act(() => {
      harness.result.current.setSettingsDirty(true);
      harness.result.current.setSettingsMutating(true);
    });

    act(() => {
      harness.result.current.requestMode("workspace");
    });
    expect(setMode).not.toHaveBeenCalled();
    expect(harness.result.current.dialogOpen).toBe(true);
    expect(harness.result.current.isMutating).toBe(true);

    // 写请求尚未结束时，丢弃离开与关闭框均不得放行。
    act(() => {
      harness.result.current.discardAndLeave();
      harness.result.current.stay();
    });
    expect(setMode).not.toHaveBeenCalled();
    expect(harness.result.current.dialogOpen).toBe(true);

    // 保存成功：脏状态与在途状态同时结束，确认框自动收起。
    act(() => {
      harness.result.current.setSettingsDirty(false);
      harness.result.current.setSettingsMutating(false);
    });
    expect(harness.result.current.dialogOpen).toBe(false);
  });
});
