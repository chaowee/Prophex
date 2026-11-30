import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/ui/utils";

interface InteractiveRowProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "title"> {
  title: ReactNode;
  selected?: boolean;
}

export function InteractiveRow({ title, selected = false, className, type = "button", ...props }: InteractiveRowProps) {
  return (
    <button
      type={type}
      // aria-pressed 表示"持续状态（选中/未选中）"而非一次性动作：用它是对的，
      // 虽然它让"行可点击"这个导航语义稍稍弱化——这里是一组互斥配置项，
      // 用状态切换比用链接跳转更贴切，代价（读屏弱化了"点击"提示）是刻意接受的。
      aria-pressed={selected}
      className={cn("interactive-row", selected && "is-active", className)}
      {...props}
    >
      <span className="interactive-row__copy">
        <strong>{title}</strong>
      </span>
    </button>
  );
}
