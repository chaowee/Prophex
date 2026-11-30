import * as SelectPrimitive from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";
import { useId } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { cn } from "@/ui/utils";

interface SelectOption {
  label: string;
  value: string;
  /** 占位项（如「新会话」）不允许被选中。 */
  disabled?: boolean;
}

interface SelectProps {
  value: string;
  onValueChange: (value: string) => void;
  options: SelectOption[];
  ariaLabel?: string;
  /** 在飞时按住：设置页保存期间不允许改，否则回包会把这段编辑静默吞掉。 */
  disabled?: boolean;
  /** 触发器两档：default 36（与输入同高）、dense 28（与 dense 按钮同排）。 */
  size?: "default" | "dense";
  /** 触发器形态：field 是表单字段；quiet 是工具栏里的行内芯片（无框、hover 墨）。 */
  variant?: "field" | "quiet";
}

export function Select({
  value,
  onValueChange,
  options,
  ariaLabel,
  disabled = false,
  size = "default",
  variant = "field",
}: SelectProps) {
  const t = useT();
  // AGENTS §6：可访问名不许被兜底 aria-label 覆盖。trigger 上有可见文字时（已选中的那一项）
  // 就不该再发一个 aria-label——否则读屏念的是"请选择"，而不是用户正看着的那个值。
  // 调用方显式给的 ariaLabel 优先；只有当 trigger 上确实没有文字可读时才补兜底名。
  const selectedOption = options.find((option) => option.value === value);
  const showsVisibleText = Boolean(selectedOption?.label);
  const valueLabelId = useId();
  return (
    <SelectPrimitive.Root value={value} onValueChange={onValueChange} disabled={disabled}>
      <SelectPrimitive.Trigger
        aria-label={ariaLabel ?? (showsVisibleText ? undefined : t("请选择"))}
        // `combobox` 不按"内容"取名（ARIA 规定它只认作者给的名字），所以把可见文字那一段
        // 用 id 指过去——名字就是用户看见的那句，而不是另编的一句兜底话。
        aria-labelledby={ariaLabel === undefined && showsVisibleText ? valueLabelId : undefined}
        className={cn(
          "inline-flex w-full min-w-0 items-center justify-between gap-2 rounded-[var(--radius-input)] border border-border-default bg-[var(--surface-control)] type-body-md text-text-primary outline-none [transition:border-color_var(--motion-duration-hover)_var(--motion-easing-hover),background-color_var(--motion-duration-hover)_var(--motion-easing-hover)] hover:border-[var(--border-hover)] focus-visible:border-accent-primary focus-visible:shadow-[var(--shadow-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:border-border-default",
          size === "dense" ? "h-[var(--control-height-dense)] px-2" : "h-[var(--control-height-large)] px-3",
          // quiet 覆盖 base 的框/底/焦点环：它是工具栏里的一枚文字芯片，不是表单字段。
          variant === "quiet"
            ? "w-auto border-transparent bg-transparent text-text-secondary [font-weight:var(--weight-medium)] hover:border-transparent hover:bg-[var(--ink-hover)] hover:text-text-primary focus-visible:border-transparent focus-visible:shadow-none focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-primary)]"
            : "",
        )}
      >
        <span id={valueLabelId} className="min-w-0 flex-1 truncate text-left">
          <SelectPrimitive.Value />
        </span>
        <SelectPrimitive.Icon>
          <ChevronDown className={cn("shrink-0 text-text-tertiary", variant === "quiet" ? "h-3.5 w-3.5" : "h-4 w-4")} />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          className="z-50 min-w-[200px] overflow-hidden rounded-[var(--radius-card)] border border-border-subtle bg-[var(--color-popover)] p-[var(--space-6)] shadow-[var(--shadow-lg)] [transform-origin:top_left] data-[state=open]:animate-[pop-drop_var(--motion-duration-press)_var(--motion-easing-press)_backwards,veil-in_var(--motion-duration-veilIn)_var(--motion-easing-veilIn)_backwards] data-[state=closed]:animate-[overlay-out_var(--motion-duration-linger)_var(--motion-easing-exit)_both] data-[state=closed]:pointer-events-none"
        >
          <SelectPrimitive.Viewport>
            {options.map((option) => (
              <SelectPrimitive.Item
                key={option.value}
                value={option.value}
                disabled={option.disabled}
                className="relative flex min-h-[var(--control-height-base)] cursor-pointer select-none items-center rounded-[var(--radius-tool)] px-8 py-2 pr-3 type-body-md text-text-primary outline-none [transition:background-color_var(--motion-duration-hover)_var(--motion-easing-hover)] hover:bg-[var(--ink-hover)] focus:bg-[var(--ink-hover)] data-[disabled]:pointer-events-none data-[disabled]:opacity-50 data-[state=checked]:bg-[var(--ink-active)]"
              >
                <SelectPrimitive.ItemIndicator className="absolute left-3">
                  <Check className="h-4 w-4 text-accent-primary" />
                </SelectPrimitive.ItemIndicator>
                <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}
