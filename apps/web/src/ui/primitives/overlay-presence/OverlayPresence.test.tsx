import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OverlayPresence } from "./OverlayPresence";

function Surface({ open }: { open: boolean }) {
  return (
    <OverlayPresence open={open}>
      <div data-overlay-surface="" data-testid="surface" />
    </OverlayPresence>
  );
}

describe("OverlayPresence", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps a closing surface mounted until the exit animation ends", () => {
    vi.useFakeTimers();
    const { rerender } = render(<Surface open={false} />);
    expect(screen.queryByTestId("surface")).toBeNull();

    rerender(<Surface open />);
    expect(screen.getByTestId("surface")).toBeTruthy();

    rerender(<Surface open={false} />);
    expect(screen.getByTestId("surface")).toBeTruthy();
    const wrapper = screen.getByTestId("surface").parentElement;
    expect(wrapper?.getAttribute("data-state")).toBe("closed");
    expect(wrapper?.getAttribute("aria-hidden")).toBe("true");
    expect(wrapper?.hasAttribute("inert")).toBe(true);

    act(() => {
      vi.advanceTimersByTime(180);
    });
    expect(screen.queryByTestId("surface")).toBeNull();
  });

  it("cancels the pending unmount when reopened during exit", () => {
    vi.useFakeTimers();
    const { rerender } = render(<Surface open />);
    rerender(<Surface open={false} />);

    rerender(<Surface open />);
    expect(screen.getByTestId("surface").parentElement?.getAttribute("data-state")).toBe("open");

    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.getByTestId("surface")).toBeTruthy();
  });
});
