import { render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useChartContextFade } from "./use-chart-context-fade";

function Harness({
  symbol,
  dataSymbol,
  hasData,
  timeframe = "1h",
}: {
  symbol: string;
  dataSymbol: string | null;
  hasData: boolean;
  timeframe?: string;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useChartContextFade({ symbol, dataSymbol, hasData, timeframe, containerRef: ref });
  return (
    <div className="chart-panel__stage">
      <div ref={ref} />
    </div>
  );
}

const originalAnimate = Element.prototype.animate;
const originalMatchMedia = window.matchMedia;
let animateSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  animateSpy = vi.fn(() => ({ cancel: vi.fn() }) as unknown as Animation);
  Object.defineProperty(Element.prototype, "animate", { configurable: true, writable: true, value: animateSpy });
});

afterEach(() => {
  if (originalAnimate) {
    Object.defineProperty(Element.prototype, "animate", {
      configurable: true,
      writable: true,
      value: originalAnimate,
    });
  } else {
    delete (Element.prototype as { animate?: unknown }).animate;
  }
  if (originalMatchMedia) {
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: originalMatchMedia,
    });
  } else {
    delete (window as { matchMedia?: unknown }).matchMedia;
  }
});

describe("useChartContextFade", () => {
  it("does not play on the first mount", () => {
    render(<Harness symbol="BTCUSDT" dataSymbol="BTCUSDT" hasData />);
    expect(animateSpy).not.toHaveBeenCalled();
  });

  it("waits for the new symbol's own data, then fades the stage", () => {
    const view = render(<Harness symbol="BTCUSDT" dataSymbol="BTCUSDT" hasData />);
    view.rerender(<Harness symbol="ETHUSDT" dataSymbol="BTCUSDT" hasData />);
    // 旧交易对的数据还在：这时淡入等于给旧图做动画，必须等新载荷。
    expect(animateSpy).not.toHaveBeenCalled();

    view.rerender(<Harness symbol="ETHUSDT" dataSymbol="ETHUSDT" hasData />);
    expect(animateSpy).toHaveBeenCalledTimes(1);
    expect(animateSpy.mock.calls[0]?.[0]).toEqual([{ opacity: 0 }, { opacity: 1 }]);
  });

  it("does not fade on a timeframe switch inside the same symbol", () => {
    const view = render(<Harness symbol="BTCUSDT" dataSymbol="BTCUSDT" hasData timeframe="1h" />);
    view.rerender(<Harness symbol="BTCUSDT" dataSymbol="BTCUSDT" hasData timeframe="4h" />);
    expect(animateSpy).not.toHaveBeenCalled();
  });

  it("skips when the user prefers reduced motion", () => {
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: vi.fn(() => ({ matches: true })),
    });
    const view = render(<Harness symbol="BTCUSDT" dataSymbol="BTCUSDT" hasData />);
    view.rerender(<Harness symbol="ETHUSDT" dataSymbol={null} hasData={false} />);
    view.rerender(<Harness symbol="ETHUSDT" dataSymbol="ETHUSDT" hasData />);
    expect(animateSpy).not.toHaveBeenCalled();
  });
});
