import { useEffect, useState } from "react";

import { clearDesktopHandoff, isDesktopHandoff } from "@/ui/lib/desktop-bridge";

/**
 * 桌面启动动画向真实工作台交棒时的纯纸白（`--brand-50`）淡出幕布，
 * 消除导航与首帧挂载之间的视觉跳变；完成后立即卸载。
 */
export function DesktopHandoffVeil() {
  const [visible, setVisible] = useState(() => isDesktopHandoff());
  const [revealing, setRevealing] = useState(false);

  useEffect(() => {
    if (!visible) return;
    let raf2 = 0;
    let timer = 0;
    const raf1 = window.requestAnimationFrame(() => {
      raf2 = window.requestAnimationFrame(() => {
        setRevealing(true);
        timer = window.setTimeout(() => {
          clearDesktopHandoff();
          setVisible(false);
        }, 360);
      });
    });
    return () => {
      window.cancelAnimationFrame(raf1);
      window.cancelAnimationFrame(raf2);
      window.clearTimeout(timer);
    };
  }, [visible]);

  if (!visible) return null;
  return <div aria-hidden="true" className={`desktop-handoff-veil${revealing ? " is-revealing" : ""}`} />;
}
