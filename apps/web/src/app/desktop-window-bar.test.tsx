import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DesktopHandoffVeil } from "./desktop-handoff-veil";
import { DesktopWindowBar } from "./desktop-window-bar";

describe("DesktopWindowBar & DesktopHandoffVeil", () => {
  afterEach(() => {
    delete window.__PROPHEX_DESKTOP__;
    delete window.__TAURI__;
    document.documentElement.classList.remove("is-desktop-handoff");
    vi.restoreAllMocks();
  });

  it("invokes minimize, maximize toggle, and hide-to-tray commands via Tauri IPC", async () => {
    const invoke = vi.fn(async (...callArgs: [string, Record<string, unknown>?]): Promise<unknown> => {
      const [command] = callArgs;
      if (command === "desktop_window_is_maximized") return false;
      if (command === "desktop_window_toggle_maximize") return true;
      return undefined;
    });
    window.__PROPHEX_DESKTOP__ = true;
    window.__TAURI__ = {
      core: {
        invoke: <T = unknown,>(command: string, args?: Record<string, unknown>): Promise<T> =>
          invoke(command, args) as Promise<T>,
      },
    };

    render(<DesktopWindowBar />);

    fireEvent.click(screen.getByRole("button", { name: "最小化" }));
    expect(invoke).toHaveBeenCalledWith("desktop_window_minimize", undefined);

    fireEvent.click(screen.getByRole("button", { name: "最大化" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "还原窗口" })).toBeTruthy();
    });
    expect(invoke).toHaveBeenCalledWith("desktop_window_toggle_maximize", undefined);

    fireEvent.click(screen.getByRole("button", { name: "隐藏到系统托盘" }));
    expect(invoke).toHaveBeenCalledWith("desktop_window_hide_to_tray", undefined);
  });

  it("renders handoff veil only when desktop_handoff class is present and clears it after reveal", async () => {
    const { container: idle } = render(<DesktopHandoffVeil />);
    expect(idle.querySelector(".desktop-handoff-veil")).toBeNull();

    document.documentElement.classList.add("is-desktop-handoff");
    const { container } = render(<DesktopHandoffVeil />);
    expect(container.querySelector(".desktop-handoff-veil")).not.toBeNull();

    await waitFor(
      () => {
        expect(container.querySelector(".desktop-handoff-veil")).toBeNull();
      },
      { timeout: 1500 },
    );
    expect(document.documentElement.classList.contains("is-desktop-handoff")).toBe(false);
  });
});
