import { forwardRef, useId, type InputHTMLAttributes } from "react";
import { cn } from "@/ui/utils";

interface TextInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "size"> {
  label?: string;
  /** 高度两档：default 36（与文本域同高）、dense 28（与 dense 按钮同排）。 */
  size?: "default" | "dense";
}

export const TextInput = forwardRef<HTMLInputElement, TextInputProps>(function TextInput(
  { label, className, id, size = "default", ...props },
  ref,
) {
  const reactId = useId();
  const inputId = id ?? reactId;
  const input = (
    <input
      ref={ref}
      id={inputId}
      className={cn(
        "w-full rounded-[var(--radius-input)] border border-border-default bg-white type-body-md text-text-primary outline-none [transition:border-color_var(--motion-duration-hover)_var(--motion-easing-hover),background-color_var(--motion-duration-hover)_var(--motion-easing-hover)] placeholder:text-text-quaternary focus-visible:border-accent-primary focus-visible:shadow-[var(--shadow-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50",
        size === "dense" ? "h-[var(--control-height-dense)] px-2" : "h-[var(--control-height-large)] px-3",
        className,
      )}
      {...props}
    />
  );

  if (!label) {
    return input;
  }

  return (
    <label htmlFor={inputId} className="grid gap-1 type-label-sm text-text-tertiary">
      <span>{label}</span>
      {input}
    </label>
  );
});
