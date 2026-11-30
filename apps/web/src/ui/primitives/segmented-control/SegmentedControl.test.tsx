import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { SegmentedControl } from "./SegmentedControl";

const options = [
  { label: "甲", value: "a" },
  { label: "乙", value: "b" },
  { label: "丙", value: "c" },
];

describe("SegmentedControl 的 radiogroup 键盘契约", () => {
  it("整组只占一个 Tab 位：停在选中的那一项上", () => {
    render(<SegmentedControl options={options} value="b" onValueChange={vi.fn()} ariaLabel="档位" />);
    expect(screen.getByRole("radio", { name: "甲" }).tabIndex).toBe(-1);
    expect(screen.getByRole("radio", { name: "乙" }).tabIndex).toBe(0);
    expect(screen.getByRole("radio", { name: "丙" }).tabIndex).toBe(-1);
  });

  it("受控值不在选项里时仍有一个 Tab 入口（退回第一项）", () => {
    render(<SegmentedControl options={options} value="" onValueChange={vi.fn()} ariaLabel="档位" />);
    expect(screen.getByRole("radio", { name: "甲" }).tabIndex).toBe(0);
  });

  it("方向键换选中并把焦点跟过去，还会绕回两端", () => {
    const onValueChange = vi.fn();
    render(<SegmentedControl options={options} value="a" onValueChange={onValueChange} ariaLabel="档位" />);
    const first = screen.getByRole("radio", { name: "甲" });

    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(onValueChange).toHaveBeenLastCalledWith("b");
    // 焦点必须跟着走：roving tabindex 的整组只有一个 Tab 位，焦点不跟就等于键盘进不去那一项。
    expect(document.activeElement).toBe(screen.getByRole("radio", { name: "乙" }));

    fireEvent.keyDown(screen.getByRole("radio", { name: "乙" }), { key: "ArrowLeft" });
    expect(onValueChange).toHaveBeenLastCalledWith("a");
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(first, { key: "End" });
    expect(onValueChange).toHaveBeenLastCalledWith("c");
    fireEvent.keyDown(first, { key: "Home" });
    expect(onValueChange).toHaveBeenLastCalledWith("a");

    fireEvent.keyDown(screen.getByRole("radio", { name: "丙" }), { key: "ArrowRight" });
    expect(onValueChange).toHaveBeenLastCalledWith("a"); // 最右再往右 = 绕回最左
  });

  it("没有选项时按键什么都不做（不许拿 length-1 去索引）", () => {
    const onValueChange = vi.fn();
    const { container } = render(<SegmentedControl options={[]} value="" onValueChange={onValueChange} />);
    fireEvent.keyDown(container.firstElementChild as HTMLElement, { key: "ArrowRight" });
    expect(onValueChange).not.toHaveBeenCalled();
  });
});
