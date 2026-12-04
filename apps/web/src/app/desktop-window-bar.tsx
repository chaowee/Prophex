import { Copy, Minus, Square, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import {
  hideDesktopWindowToTray,
  isDesktopWindowMaximized,
  minimizeDesktopWindow,
  toggleMaximizeDesktopWindow,
} from "@/ui/lib/desktop-bridge";
import { useT } from "@/ui/lib/i18n/ui-language";

/**
 * 无边框桌面壳顶轨（30px 同底色）：左侧留空，中间整条支持原生拖拽与双击最大化，
 * 右侧保留克制的最小化 / 最大化 / 隐藏到系统托盘三枚图标按钮。
 */
export function DesktopWindowBar() {
  const t = useT();
  const [maximized, setMaximized] = useState(false);

  useEffect(() => {
    let active = true;
    const syncMaximized = () => {
      void isDesktopWindowMaximized().then((next) => {
        if (active) setMaximized(next);
      });
    };
    syncMaximized();
    window.addEventListener("resize", syncMaximized);
    return () => {
      active = false;
      window.removeEventListener("resize", syncMaximized);
    };
  }, []);

  const handleToggleMaximize = useCallback(() => {
    void toggleMaximizeDesktopWindow().then(setMaximized);
  }, []);

  return (
    <div className="desktop-window-bar" data-testid="desktop-window-bar">
      <div
        aria-hidden="true"
        className="desktop-window-bar__drag"
        data-tauri-drag-region=""
        onDoubleClick={handleToggleMaximize}
      />
      <div aria-label={t("窗口控制")} className="desktop-window-bar__actions" role="group">
        <button
          aria-label={t("最小化")}
          className="desktop-window-bar__btn"
          onClick={minimizeDesktopWindow}
          title={t("最小化")}
          type="button"
        >
          <Minus aria-hidden="true" size={12} strokeWidth={1.75} />
        </button>
        <button
          aria-label={maximized ? t("还原窗口") : t("最大化")}
          className="desktop-window-bar__btn"
          onClick={handleToggleMaximize}
          title={maximized ? t("还原窗口") : t("最大化")}
          type="button"
        >
          {maximized ? (
            <Copy aria-hidden="true" size={11} strokeWidth={1.75} />
          ) : (
            <Square aria-hidden="true" size={10} strokeWidth={1.75} />
          )}
        </button>
        <button
          aria-label={t("隐藏到系统托盘")}
          className="desktop-window-bar__btn desktop-window-bar__btn--close"
          onClick={hideDesktopWindowToTray}
          title={t("隐藏到系统托盘")}
          type="button"
        >
          <X aria-hidden="true" size={13} strokeWidth={1.75} />
        </button>
      </div>
    </div>
  );
}
