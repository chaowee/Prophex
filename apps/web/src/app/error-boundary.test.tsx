import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "./error-boundary";

function FlakyChild({ crash }: { crash: boolean }) {
  if (crash) {
    throw new Error("boom");
  }
  return <div>正常视图</div>;
}

describe("ErrorBoundary", () => {
  it("recovers automatically when resetKey changes to a healthy view", () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const { rerender } = render(
        <ErrorBoundary compact resetKey="BTCUSDT">
          <FlakyChild crash />
        </ErrorBoundary>,
      );

      expect(screen.getByRole("alert")).toBeTruthy();
      expect(screen.getByText("页面出错")).toBeTruthy();

      rerender(
        <ErrorBoundary compact resetKey="ETHUSDT">
          <FlakyChild crash={false} />
        </ErrorBoundary>,
      );

      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByText("正常视图")).toBeTruthy();
    } finally {
      errorSpy.mockRestore();
    }
  });

  it("recovers in-place when clicking retry in compact mode", () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    let shouldCrash = true;
    function Recoverable() {
      if (shouldCrash) throw new Error("transient");
      return <div>已恢复</div>;
    }
    try {
      render(
        <ErrorBoundary compact resetKey="workspace">
          <Recoverable />
        </ErrorBoundary>,
      );

      expect(screen.getByText("页面出错")).toBeTruthy();
      shouldCrash = false;
      fireEvent.click(screen.getByRole("button", { name: "重试" }));

      expect(screen.getByText("已恢复")).toBeTruthy();
    } finally {
      errorSpy.mockRestore();
    }
  });
});
