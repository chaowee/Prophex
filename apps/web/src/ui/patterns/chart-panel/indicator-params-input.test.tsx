import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { IndicatorParamsInput } from "./indicator-params-input";

it("allows clearing params when the catalog minCount is zero", () => {
  const onCommit = vi.fn();
  render(<IndicatorParamsInput type="cvd" params={[20]} onCommit={onCommit} />);

  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "" } });
  fireEvent.blur(input);

  expect(onCommit).toHaveBeenCalledWith([]);
});

it("rejects clearing params when the catalog requires at least one", () => {
  const onCommit = vi.fn();
  render(<IndicatorParamsInput type="rsi" params={[6, 12, 24]} onCommit={onCommit} />);

  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "" } });
  fireEvent.blur(input);

  expect(onCommit).not.toHaveBeenCalled();
  expect(screen.getByRole("status").textContent).toContain("参数不能为空");
});
