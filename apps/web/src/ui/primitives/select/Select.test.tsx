import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Select } from "./Select";

const OPTIONS = [
  { label: "1 小时", value: "1h" },
  { label: "1 天", value: "1d" },
];

describe("Select", () => {
  it("names the trigger with the selected value's own text", () => {
    render(<Select value="1d" onValueChange={vi.fn()} options={OPTIONS} />);

    // AGENTS §6：有可见文字时名字就得是那句可见文字。以前发的是 aria-label="请选择周期"，
    // 于是读屏念的是占位符而不是用户正看着的"1 天"。
    // （那个 `placeholder` 口子全仓零调用方，2026-09-26 已删——。）
    expect(screen.getByRole("combobox", { name: "1 天" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "请选择周期" })).toBeNull();
  });

  it("keeps an explicit ariaLabel authoritative", () => {
    render(<Select value="1d" onValueChange={vi.fn()} options={OPTIONS} ariaLabel="参考周期" />);

    expect(screen.getByRole("combobox", { name: "参考周期" })).toBeTruthy();
  });

  it("names the trigger only when there is nothing on it to read", () => {
    render(<Select value="" onValueChange={vi.fn()} options={OPTIONS} />);

    // 没选中：纯空节点不能被读屏念成不可名状，这一格才用兜底名。
    expect(screen.getByRole("combobox", { name: "请选择" })).toBeTruthy();
  });

  it("holds the trigger while disabled", () => {
    render(<Select value="1d" onValueChange={vi.fn()} options={OPTIONS} disabled />);

    // 在飞时按住：设置页保存期间不允许改，否则回包会把这段编辑静默吞掉。
    expect((screen.getByRole("combobox", { name: "1 天" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers a dense trigger for a control row", () => {
    render(<Select value="1d" onValueChange={vi.fn()} options={OPTIONS} size="dense" />);

    // 同排控件同高：会话头与输入区里的下拉要和 dense 按钮一样是 28。
    expect(screen.getByRole("combobox", { name: "1 天" }).className).toContain("h-[var(--control-height-dense)]");
  });
});
