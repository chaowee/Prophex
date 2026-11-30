import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes, type PropsWithChildren, type ReactNode } from "react";
import { useT } from "@/ui/lib/i18n/ui-language";
import { cn } from "@/ui/utils";

const buttonVariants = cva(
  // hover 底色 120ms、按压 290ms 弹簧——时长也走令牌，别在调用点抄数值。
  // 文字档**只由 size 档点名**：基串不再带 type-control-*，否则基串与 dense 的两个控制类
  // 同特异性共存，谁赢取决于 typography.css 里的先后（dense 的字号就是这么被静默盖掉的）。
  "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-pill border [transition:background-color_var(--motion-duration-hover)_var(--motion-easing-hover),border-color_var(--motion-duration-hover)_var(--motion-easing-hover),color_var(--motion-duration-hover)_var(--motion-easing-hover),transform_var(--motion-duration-press)_var(--motion-easing-press)] active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-primary)] disabled:cursor-not-allowed disabled:opacity-60 disabled:active:scale-100",
  {
    variants: {
      variant: {
        solid:
          "button-solid border-[var(--btn-solid-bg)] bg-[var(--btn-solid-bg)] text-white hover:bg-[var(--btn-solid-hover)] hover:border-[var(--btn-solid-hover)] disabled:bg-[var(--btn-solid-disabled)] disabled:border-[var(--btn-solid-disabled)] disabled:text-white",
        ghost: "border-transparent text-text-secondary hover:border-transparent hover:text-text-primary",
        quiet:
          "border-transparent bg-transparent text-text-secondary hover:border-transparent hover:bg-[var(--ink-hover)] hover:text-text-primary",
        "danger-ghost":
          "border-transparent bg-transparent text-[var(--btn-danger-text)] hover:bg-[var(--btn-danger-bg)]",
      },
      // 高度只取 `--control-height-*` 档：dense 28、default/compact 同高 30（差别在
      // 最小宽度）、wide 36（与输入同高的一条）。文字档对齐 DS-Bot 的按钮配方（bt-soft
      // 36px→14px、bt-soft-sm 28px→12px，全控制件常规字重）：dense/compact 12、default 13、
      // wide 14；内距随 DS-Bot（28px 档 12、36px 档 16）。胶囊形状按元素分配：按钮
      // 一族 999（`rounded-pill` 的桥在 semantic.ts，缺键即直角——）；按压 290ms 弹簧
      // hover 底色 120ms。
      size: {
        default: "h-[var(--control-height-base)] px-3 type-control-md",
        dense: "h-[var(--control-height-dense)] px-3 type-control-sm",
        compact: "h-[var(--control-height-base)] min-w-[68px] px-3 type-control-sm",
        wide: "h-[var(--control-height-large)] min-w-[128px] px-4 type-control-lg",
      },
    },
    defaultVariants: {
      variant: "solid",
      size: "default",
    },
  },
);

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  leadingIcon?: ReactNode;
  trailingIcon?: ReactNode;
  "aria-busy"?: boolean;
  "aria-label"?: string;
}

export const Button = forwardRef<HTMLButtonElement, PropsWithChildren<ButtonProps>>(function Button(
  {
    className,
    variant,
    size,
    leadingIcon,
    trailingIcon,
    children,
    type = "button",
    disabled,
    "aria-busy": ariaBusy,
    "aria-label": ariaLabel,
    ...props
  },
  ref,
) {
  const t = useT();
  // 兜底名只留给"完全没有子节点"的按钮（图标走 leadingIcon/trailingIcon，或直接用 IconButton）。
  // 判据是"有没有子节点"而非"子节点是不是字符串"：按字符串判，<span>保存</span> 这类按钮会
  // 拿到兜底名"按钮"——可访问名不来自可见文字，读屏只念出一个占位词。有子节点就不该覆盖。
  // 空串也算"没有子节点"：`children=""` 时可见区是空的，兜底名仍然成立（显式传给
  // aria-label 的覆盖语义是已决豁免，这里不拦截）。
  const hasChildren = children !== undefined && children !== null && children !== "";

  return (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size }), className)}
      type={type}
      disabled={disabled}
      aria-disabled={disabled || undefined}
      aria-busy={ariaBusy || undefined}
      aria-label={ariaLabel ?? (hasChildren ? undefined : t("按钮"))}
      {...props}
    >
      {leadingIcon}
      {children}
      {trailingIcon}
    </button>
  );
});
