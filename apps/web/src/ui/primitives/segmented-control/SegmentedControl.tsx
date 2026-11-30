import { useLayoutEffect, useRef, type KeyboardEvent } from "react";

import { cn } from "@/ui/utils";

interface SegmentedControlOption {
  label: string;
  value: string;
}

interface SegmentedControlProps {
  value: string;
  onValueChange: (value: string) => void;
  options: SegmentedControlOption[];
  ariaLabel?: string;
  /** 项高两档：default 30、compact 28。 */
  size?: "default" | "compact";
  /** 在飞时按住：设置页保存期间不允许改，否则回包会把这段编辑静默吞掉。 */
  disabled?: boolean;
}

/**
 * 选中滑块：量测选中项的 `offsetLeft` / `offsetWidth`，
 * 以**双缘弹簧**滑过去——前缘走 320ms、后缘走 300ms（令牌 `--motion-easing-thumbLead/Trail`），
 * 滑块在移动中拉伸、落定后收齐。量测用 offset 族（不含 transform），飞行中的位移不会
 * skew 下一次。容器换尺寸由 ResizeObserver 兜住（就地重摆，不播动画）。
 */
function useSegmentedThumb(
  containerRef: React.RefObject<HTMLDivElement | null>,
  thumbRef: React.RefObject<HTMLSpanElement | null>,
  value: string,
  optionCount: number,
) {
  const initializedRef = useRef(false);

  useLayoutEffect(() => {
    const container = containerRef.current;
    const thumb = thumbRef.current;
    if (!container || !thumb) return;
    const place = (jump: boolean) => {
      const selected = container.querySelector<HTMLButtonElement>('[aria-checked="true"]');
      if (!selected) {
        thumb.dataset.hidden = "true";
        return;
      }
      delete thumb.dataset.hidden;
      thumb.style.left = `${selected.offsetLeft}px`;
      thumb.style.top = `${selected.offsetTop > 0 ? selected.offsetTop : 2}px`;
      thumb.style.width = `${selected.offsetWidth}px`;
      thumb.style.height = selected.offsetHeight > 0 ? `${selected.offsetHeight}px` : "calc(100% - 4px)";
      if (jump) {
        thumb.style.transition = "none";
        void thumb.offsetWidth;
        thumb.style.transition = "";
      }
    };
    place(!initializedRef.current);
    initializedRef.current = true;
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(() => place(true)) : null;
    observer?.observe(container);
    return () => observer?.disconnect();
  }, [containerRef, optionCount, thumbRef, value]);
}

export function SegmentedControl({
  value,
  options,
  onValueChange,
  ariaLabel,
  size = "default",
  disabled = false,
}: SegmentedControlProps) {
  // `role="radiogroup"` 自带一份键盘规约：**整组只占一个 Tab 位**，方向键在项之间移动并选中。
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const thumbRef = useRef<HTMLSpanElement | null>(null);
  // 受控值可能不在 `options` 里（例如初值为空串）：那时整组会没有 Tab 入口，所以退回第一项。
  const selectedIndex = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  );

  useSegmentedThumb(containerRef, thumbRef, value, options.length);

  const selectIndex = (index: number) => {
    const option = options[index];
    if (!option) return;
    onValueChange(option.value);
    itemRefs.current[index]?.focus();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLElement>, index: number) => {
    if (disabled) return;
    const last = options.length - 1;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      selectIndex(index >= last ? 0 : index + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      selectIndex(index <= 0 ? last : index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      selectIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      selectIndex(last);
    }
  };

  // 圆角按元素分配：容器 10px（`--radius-row`）、项与滑块 8px（`--radius-input`），
  // 同心：10 − 2 内距 = 8。容器底 = 墨色 hover 档（轨），选中项由滑块承载。
  // 项高走 `--control-height-*`：default 30、compact 28。
  const itemSizeClass =
    size === "compact"
      ? "px-3 type-control-sm min-h-[var(--control-height-dense)] whitespace-nowrap"
      : "px-4 type-control-md min-h-[var(--control-height-base)] whitespace-nowrap";

  return (
    <div
      ref={containerRef}
      role="radiogroup"
      aria-label={ariaLabel}
      aria-orientation="horizontal"
      className={cn(
        // `justify-self-start`：它常被放进 `grid` 分区里当一项，不给这一句就会被栅格拉满整行。
        "relative inline-flex max-w-full items-center justify-self-start rounded-[var(--radius-row)] bg-[var(--ink-hover)] p-[var(--space-2)]",
        "flex-wrap gap-[var(--space-2)]",
      )}
    >
      <span
        ref={thumbRef}
        aria-hidden
        data-hidden
        className="pointer-events-none absolute left-0 top-[var(--space-2)] h-[calc(100%-4px)] w-0 rounded-[var(--radius-input)] bg-[var(--surface-control)] shadow-[var(--shadow-selected)] [transition:left_var(--motion-duration-thumbTrail)_var(--motion-easing-thumbTrail),top_var(--motion-duration-thumbTrail)_var(--motion-easing-thumbTrail),width_var(--motion-duration-thumbLead)_var(--motion-easing-thumbLead),height_var(--motion-duration-thumbLead)_var(--motion-easing-thumbLead),opacity_var(--motion-duration-veilIn)_var(--motion-easing-veilIn)] data-[hidden]:opacity-0"
      />
      {options.map((option, index) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            ref={(node) => {
              itemRefs.current[index] = node;
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={disabled}
            tabIndex={index === selectedIndex ? 0 : -1}
            onKeyDown={(event) => onKeyDown(event, index)}
            onClick={() => onValueChange(option.value)}
            className={cn(
              "relative z-[1] rounded-[var(--radius-input)] text-text-secondary [transition:color_var(--motion-duration-hover)_var(--motion-easing-hover)] focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-primary)] disabled:cursor-not-allowed disabled:opacity-50",
              itemSizeClass,
              selected ? "text-text-primary" : "hover:text-text-primary",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
