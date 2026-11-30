import { forwardRef, useId, type TextareaHTMLAttributes } from "react";
import { cn } from "@/ui/utils";

type TextareaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & {
  /** 裸输入面：卡片自己提供边框/底色/聚焦环，文本域只剩文字与占位符。 */
  bare?: boolean;
};

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { className, rows = 8, bare = false, id, ...props },
  ref,
) {
  const reactId = useId();
  const textareaId = id ?? reactId;
  return (
    <textarea
      ref={ref}
      rows={rows}
      id={textareaId}
      className={cn(
        bare
          ? // 输入区井卡里的文本域：无框、无白底、无拖拽角；焦点由父卡片承担。
            "min-h-11 w-full resize-none rounded-none border-0 bg-transparent px-0 py-0 type-reading text-text-primary outline-none shadow-none placeholder:text-text-quaternary focus-visible:shadow-none disabled:cursor-not-allowed disabled:opacity-50"
          : // 焦点与 TextInput 保持同一套边框加深与焦点环配方。
            "min-h-24 w-full resize-y rounded-[var(--radius-input)] border border-border-default bg-[var(--surface-control)] px-3 py-3 type-body-md text-text-primary outline-none [transition:border-color_var(--motion-duration-hover)_var(--motion-easing-hover)] placeholder:text-text-quaternary focus-visible:border-accent-primary focus-visible:shadow-[var(--shadow-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
});
