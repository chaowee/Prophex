import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CapsuleTabs } from "./CapsuleTabs";

const ITEMS = [
  { id: "one", label: "第一" },
  { id: "two", label: "第二" },
  { id: "three", label: "第三" },
] as const;

function renderTabs(value: "one" | "two" | "three" = "one") {
  const onValueChange = vi.fn();
  render(
    <CapsuleTabs ariaLabel="测试页签" idPrefix="demo" items={ITEMS} onValueChange={onValueChange} value={value} />,
  );
  return onValueChange;
}

describe("CapsuleTabs", () => {
  it("wires tablist/tab ARIA to the shared id prefix", () => {
    renderTabs();

    expect(screen.getByRole("tablist", { name: "测试页签" })).toBeTruthy();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual(["第一", "第二", "第三"]);
    expect(tabs[0]?.getAttribute("aria-selected")).toBe("true");
    expect(tabs[1]?.getAttribute("aria-selected")).toBe("false");
    expect(tabs[0]?.id).toBe("demo-tab-one");
    expect(tabs[0]?.getAttribute("aria-controls")).toBe("demo-panel-one");
    expect(tabs[0]?.tabIndex).toBe(0);
    expect(tabs[1]?.tabIndex).toBe(-1);
  });

  it("selects on click and moves focus with the arrow keys", () => {
    const onValueChange = renderTabs();

    fireEvent.click(screen.getByRole("tab", { name: "第二" }));
    expect(onValueChange).toHaveBeenCalledWith("two");

    fireEvent.keyDown(screen.getByRole("tab", { name: "第一" }), { key: "ArrowRight" });
    expect(onValueChange).toHaveBeenLastCalledWith("two");

    fireEvent.keyDown(screen.getByRole("tab", { name: "第一" }), { key: "End" });
    expect(onValueChange).toHaveBeenLastCalledWith("three");

    fireEvent.keyDown(screen.getByRole("tab", { name: "第一" }), { key: "Home" });
    expect(onValueChange).toHaveBeenLastCalledWith("one");
  });

  it("only adds the stretch modifier when asked", () => {
    const { container, rerender } = render(
      <CapsuleTabs ariaLabel="测试页签" idPrefix="demo" items={ITEMS} onValueChange={() => {}} value="one" />,
    );
    expect(container.querySelector(".capsule-tabs")?.classList.contains("capsule-tabs--stretch")).toBe(false);

    rerender(
      <CapsuleTabs ariaLabel="测试页签" idPrefix="demo" items={ITEMS} onValueChange={() => {}} stretch value="one" />,
    );
    expect(container.querySelector(".capsule-tabs")?.classList.contains("capsule-tabs--stretch")).toBe(true);
  });
});
