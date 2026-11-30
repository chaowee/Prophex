import { cva, type VariantProps } from "class-variance-authority";
import {
  cloneElement,
  forwardRef,
  isValidElement,
  type ButtonHTMLAttributes,
  type ReactElement,
  type ReactNode,
} from "react";
import { cn } from "@/ui/utils";

const iconButtonVariants = cva(
  // 时长走令牌：hover 120ms、按压 290ms 弹簧。
  "inline-flex shrink-0 items-center justify-center border [transition:background-color_var(--motion-duration-hover)_var(--motion-easing-hover),border-color_var(--motion-duration-hover)_var(--motion-easing-hover),color_var(--motion-duration-hover)_var(--motion-easing-hover),transform_var(--motion-duration-press)_var(--motion-easing-press)] active:scale-[0.94] focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--color-primary)] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100",
  {
    variants: {
      // 圆形一族（图标按钮按元素取 999）：chip/dense/default/control/modal 全圆——
      // 差别只剩尺寸与图标大小。高度走 `--control-height-*` 档：22/28/30/36/36；
      // `chip` 是"卡片角上的小动作"那一档（自选卡的移除键）。
      size: {
        chip: "h-[var(--control-height-chip)] w-[var(--control-height-chip)] rounded-full [&>svg]:h-3 [&>svg]:w-3",
        dense: "h-[var(--control-height-dense)] w-[var(--control-height-dense)] rounded-full [&>svg]:h-3 [&>svg]:w-3",
        default: "h-[var(--control-height-base)] w-[var(--control-height-base)] rounded-full [&>svg]:h-4 [&>svg]:w-4",
        control:
          "h-[var(--control-height-large)] w-[var(--control-height-large)] rounded-full [&>svg]:h-3.5 [&>svg]:w-3.5",
        modal: "h-[var(--control-height-large)] w-[var(--control-height-large)] rounded-full [&>svg]:h-5 [&>svg]:w-5",
      },
      variant: {
        subtle:
          "border-transparent bg-transparent text-text-secondary hover:bg-[var(--ink-hover)] hover:text-text-primary",
        outlined:
          "border-border-default bg-white text-text-secondary hover:border-[var(--border-hover)] hover:bg-[var(--ink-hover)] hover:text-text-primary",
      },
    },
    defaultVariants: {
      size: "default",
      variant: "outlined",
    },
  },
);

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof iconButtonVariants> {
  icon: ReactNode;
  label: string;
}

const iconSizeClassName = {
  chip: "h-3 w-3",
  dense: "h-3 w-3",
  default: "h-4 w-4",
  control: "h-3.5 w-3.5",
  modal: "h-5 w-5",
} as const;

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { icon, label, className, size, variant, type = "button", ...props },
  ref,
) {
  const resolvedSize = size ?? "default";
  // 消费者 className 在前，size class 在后（tailwind-merge 后者优先），
  // 确保 IconButton 的 size 始终生效，不被消费者覆盖
  const resolvedIcon = isValidElement(icon)
    ? cloneElement(icon as ReactElement<{ className?: string }>, {
        className: cn((icon.props as { className?: string }).className, iconSizeClassName[resolvedSize]),
      })
    : icon;

  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cn(iconButtonVariants({ size, variant }), className)}
      {...props}
    >
      {resolvedIcon}
    </button>
  );
});
