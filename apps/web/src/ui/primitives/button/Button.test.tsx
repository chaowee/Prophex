import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Button } from "./Button";

describe("Button accessible name", () => {
  it("keeps the visible text as the name when children are elements", () => {
    // 回归护栏：兜底 aria-label 此前判据是"子节点不是字符串"，于是带 <span> 的按钮
    // 会被命名为"按钮"，可见文字不再进入可访问名（指标目录的条目正是这样丢了名字）。
    render(
      <>
        <Button>
          <span>保存</span>
        </Button>
        <Button>
          <span>MA</span>
          <span>5, 20</span>
        </Button>
      </>,
    );

    expect(screen.getByRole("button", { name: "保存" })).toBeTruthy();
    // 测试环境不加载样式表，flex 子项不会块化，相邻 span 之间不会有空格；只要求两段可见文字都进入可访问名。
    expect(screen.getByRole("button", { name: /^MA\s*5, 20$/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "按钮" })).toBeNull();
  });

  it("still falls back to a generic name when a button has no children at all", () => {
    render(<Button leadingIcon={<span data-testid="icon" />} />);

    expect(screen.getByRole("button", { name: "按钮" })).toBeTruthy();
  });

  it("lets an explicit aria-label win over the visible text", () => {
    render(<Button aria-label="删除所选图层">删除</Button>);

    expect(screen.getByRole("button", { name: "删除所选图层" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "删除" })).toBeNull();
  });
});
