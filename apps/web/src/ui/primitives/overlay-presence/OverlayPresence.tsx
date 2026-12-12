import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { motionDurationMs } from "@/ui/lib/motion";

const EXIT_GRACE_MS = 20;

/**
 * 轻量浮层的挂载生命周期：关闭后保留子节点，播完 `--motion-duration-linger` 再卸载。
 *
 * 父组件可以继续用 `open ? <Popover/> : null` 的条件写法；关闭瞬间父组件把子节点置空时，
 * 这里会缓存最后一次非空内容，避免退场动画被 React 的卸载直接吃掉。
 */
export function OverlayPresence({ open, children }: { open: boolean; children: ReactNode }) {
  const [mounted, setMounted] = useState(open);
  const rootRef = useRef<HTMLDivElement>(null);
  const lastChildrenRef = useRef<ReactNode>(children);

  if (children !== null && children !== undefined) {
    lastChildrenRef.current = children;
  }

  useLayoutEffect(() => {
    if (open) {
      setMounted(true);
      return;
    }
    if (!mounted) return;
    const duration = motionDurationMs(rootRef.current, "--motion-duration-linger", 160);
    const timer = window.setTimeout(() => setMounted(false), duration + EXIT_GRACE_MS);
    return () => window.clearTimeout(timer);
  }, [mounted, open]);

  if (!open && !mounted) return null;

  return (
    <div
      data-overlay-presence=""
      data-state={open ? "open" : "closed"}
      aria-hidden={!open || undefined}
      inert={!open || undefined}
      ref={rootRef}
      style={{ display: "contents" }}
    >
      {open ? children : lastChildrenRef.current}
    </div>
  );
}
