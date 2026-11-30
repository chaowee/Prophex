import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "./button";
import { Modal } from "./modal/Modal";
import { Select } from "./select/Select";
import { TextInput } from "./text-input";
import { Textarea } from "./textarea/Textarea";

describe("typography and modal contracts", () => {
  it("uses the canonical control, input, and modal layout classes", () => {
    const primitives = render(
      <>
        <Button>保存</Button>
        <Button size="compact">测试</Button>
        <TextInput aria-label="模型名称" value="deepseek-v4-pro" onChange={vi.fn()} />
        <Textarea aria-label="角色提示词" value="提示词内容" onChange={vi.fn()} />
        <Select ariaLabel="推理强度" value="high" onValueChange={vi.fn()} options={[{ label: "高", value: "high" }]} />
      </>,
    );

    expect(screen.getByRole("button", { name: "保存" }).className).toContain("type-control-md");
    expect(screen.getByRole("button", { name: "测试" }).className).toContain("type-control-sm");
    expect(screen.getByLabelText("模型名称").className).toContain("type-body-md");
    expect(screen.getByLabelText("角色提示词").className).toContain("type-body-md");
    expect(screen.getByRole("combobox", { name: "推理强度" }).className).toContain("type-body-md");

    primitives.unmount();
    render(
      <Modal open onOpenChange={vi.fn()} title="运行规则" footer={<Button>完成</Button>}>
        内容
      </Modal>,
    );
    expect(screen.getByText("运行规则").className).toContain("type-title-lg");
    // 宽度档与三条带的内距：默认档仍是 760px；正文上下 20px（`py-5`）与头/脚同呼吸。
    expect(screen.getByRole("dialog").className).toContain("w-[min(760px,calc(100vw-64px))]");
    expect(screen.getByRole("dialog").className).toContain("grid-rows-[auto_minmax(0,1fr)_auto]");
    expect(screen.getByRole("dialog").querySelector(".overflow-y-auto")?.className).toContain("py-5");
    // 控件高度只取令牌：40/34/28/32 那批写死的高度已收进 --control-height-*；
    // 图标尺寸走 Tailwind 标准档（h-5 = 20px），不再写 `h-[20px]` 那种任意值。
    expect(screen.getByRole("button", { name: "关闭" }).className).toContain("h-[var(--control-height-large)]");
    expect(screen.getByRole("button", { name: "关闭" }).querySelector("svg")?.className.baseVal).toContain("h-5");
    expect(screen.getByRole("button", { name: "完成" }).parentElement?.className).toContain("justify-end");
  });
});
