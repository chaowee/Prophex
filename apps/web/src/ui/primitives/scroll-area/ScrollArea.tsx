import type { HTMLAttributes, PropsWithChildren } from "react";
import { cn } from "@/ui/utils";

interface ScrollAreaProps extends PropsWithChildren {
  className?: string;
  viewportClassName?: string;
  contentClassName?: string;
  /** 无障碍标签，提供 region 角色的可访问名称 */
  ariaLabel?: string;
}

export function ScrollArea({
  children,
  className,
  viewportClassName,
  contentClassName,
  ariaLabel,
  ...props
}: ScrollAreaProps & Omit<HTMLAttributes<HTMLDivElement>, "children">) {
  const accessible = Boolean(ariaLabel);
  return (
    <div
      className={cn("scroll-area", className)}
      role={accessible ? "region" : undefined}
      aria-label={accessible ? ariaLabel : undefined}
      tabIndex={accessible ? 0 : undefined}
      {...props}
    >
      <div className={cn("scroll-area__viewport", viewportClassName)}>
        <div className={cn("scroll-area__content", contentClassName)}>{children}</div>
      </div>
    </div>
  );
}
