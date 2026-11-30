import { useRef, type KeyboardEvent, type MutableRefObject } from "react";

import { cn } from "@/ui/utils";

export interface CapsuleTabItem<T extends string> {
  id: T;
  label: string;
}

interface CapsuleTabsProps<T extends string> {
  items: readonly CapsuleTabItem<T>[];
  value: T;
  onValueChange: (id: T) => void;
  ariaLabel: string;
  /** 页签与面板 id 的统一前缀：`${idPrefix}-tab-${id}` / `${idPrefix}-panel-${id}`。 */
  idPrefix: string;
  /** 等分拉伸（研究坞）；默认按内容宽度（技术输入弹窗）。 */
  stretch?: boolean;
  /** 外部保留的页签 ref（研究坞用它把焦点移回页签）。 */
  tabRefs?: MutableRefObject<Partial<Record<T, HTMLButtonElement | null>>>;
  className?: string;
}

/**
 * 共享胶囊页签：研究坞与「技术输入」弹窗共用一套视觉与键盘规约。
 *
 * 形状仍是胶囊族（透明底 + 墨色叠加），不是 `SegmentedControl` 的白滑块：
 * 两者承担的是不同的语义（页签 vs 单选值），这里保留 `role="tablist"` / `aria-selected`。
 * `stretch` 只是布局档：研究坞四等分，弹窗按内容宽度左对齐——它在 760px 弹窗里不再被
 * 拉成三个大灰块。
 */
export function CapsuleTabs<T extends string>({
  items,
  value,
  onValueChange,
  ariaLabel,
  idPrefix,
  stretch = false,
  tabRefs,
  className,
}: CapsuleTabsProps<T>) {
  const internalRefs = useRef<Partial<Record<T, HTMLButtonElement | null>>>({});
  const refs = tabRefs ?? internalRefs;
  const selectedIndex = Math.max(
    0,
    items.findIndex((item) => item.id === value),
  );

  const selectAt = (index: number) => {
    const item = items[index];
    if (!item) return;
    onValueChange(item.id);
    refs.current[item.id]?.focus();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const last = items.length - 1;
    if (event.key === "ArrowRight") {
      event.preventDefault();
      selectAt(index >= last ? 0 : index + 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      selectAt(index <= 0 ? last : index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      selectAt(0);
    } else if (event.key === "End") {
      event.preventDefault();
      selectAt(last);
    }
  };

  return (
    <div
      aria-label={ariaLabel}
      className={cn("capsule-tabs", stretch && "capsule-tabs--stretch", className)}
      role="tablist"
    >
      {items.map((item, index) => {
        const selected = item.id === value;
        return (
          <button
            key={item.id}
            ref={(element) => {
              refs.current[item.id] = element;
            }}
            aria-controls={`${idPrefix}-panel-${item.id}`}
            aria-selected={selected}
            className={cn("capsule-tabs__tab", selected && "is-active")}
            id={`${idPrefix}-tab-${item.id}`}
            onClick={() => onValueChange(item.id)}
            onKeyDown={(event) => handleKeyDown(event, index)}
            role="tab"
            tabIndex={index === selectedIndex ? 0 : -1}
            type="button"
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
