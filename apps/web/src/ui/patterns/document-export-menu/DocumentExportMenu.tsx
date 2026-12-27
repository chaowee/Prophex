import { useEffect, useId, useRef, useState, type FocusEvent, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { ChevronDown } from "lucide-react";

import { exportOutcomeFromDesktopError, notifyExportSaveOutcome, type ExportSaveOutcome } from "@/ui/lib/export-save";
import { useT } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { Button } from "@/ui/primitives/button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

type DocumentExportActionResult = boolean | ExportSaveOutcome | void | Promise<boolean | ExportSaveOutcome | void>;

interface DocumentExportMenuProps {
  menuLabel?: string;
  onExportHtml: () => DocumentExportActionResult;
  onExportMarkdown: () => DocumentExportActionResult;
  onPrint?: () => DocumentExportActionResult;
}

const MENU_MIN_WIDTH_PX = 260;

/**
 * 报告与战略研报共用的轻量导出菜单：收束为「HTML 独立文档 / Markdown 文档 / 打印存 PDF」三项，
 * 支持 WAI-ARIA 菜单键盘导航、展开态与箭头旋转、窄屏左对齐防裁切、异步防连点与结果反馈。
 */
export function DocumentExportMenu({ menuLabel, onExportHtml, onExportMarkdown, onPrint }: DocumentExportMenuProps) {
  const t = useT();
  const notify = useOptionalNotify();
  const menuId = useId();
  const [open, setOpen] = useState(false);
  const [alignLeft, setAlignLeft] = useState(false);
  const [busy, setBusy] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const pendingFocusIndexRef = useRef<number | null>(null);

  const menuItems = () => Array.from(panelRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);

  const openMenu = (focusIndex: number | null = null) => {
    const rect = triggerRef.current?.getBoundingClientRect();
    setAlignLeft(Boolean(rect && rect.right < MENU_MIN_WIDTH_PX));
    pendingFocusIndexRef.current = focusIndex;
    setOpen(true);
  };

  useEffect(() => {
    if (!open) return;
    if (pendingFocusIndexRef.current !== null) {
      const targetIndex = pendingFocusIndexRef.current;
      pendingFocusIndexRef.current = null;
      const items = menuItems();
      const target = targetIndex < 0 ? items[items.length - 1] : items[targetIndex];
      target?.focus();
    }
    const onPointerDown = (event: PointerEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const handleTriggerKeyDown = (event: ReactKeyboardEvent<HTMLButtonElement>) => {
    if (busy) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      openMenu(0);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      openMenu(-1);
    }
  };

  const handleMenuKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const items = menuItems();
    if (items.length === 0) return;
    const currentIndex = items.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "ArrowDown") {
      event.preventDefault();
      items[(currentIndex + 1 + items.length) % items.length]?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      items[(currentIndex - 1 + items.length) % items.length]?.focus();
    } else if (event.key === "Home") {
      event.preventDefault();
      items[0]?.focus();
    } else if (event.key === "End") {
      event.preventDefault();
      items[items.length - 1]?.focus();
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  };

  const handleWrapBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (open && !event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setOpen(false);
    }
  };

  const runExportAction = (
    action: () => DocumentExportActionResult,
    successMessage: string,
    errorMessage: string,
    options?: { silentOnUndefined?: boolean },
  ) => {
    if (busy) return;
    setOpen(false);
    triggerRef.current?.focus();
    const finish = (result: boolean | ExportSaveOutcome | void) => {
      notifyExportSaveOutcome(notify, t, result, {
        successMessage,
        errorMessage,
        silentOnUndefined: options?.silentOnUndefined,
      });
    };
    const finishError = (error: unknown) => {
      const outcome = exportOutcomeFromDesktopError(error);
      if (outcome.errorKind && outcome.errorKind !== "write_failed") {
        notifyExportSaveOutcome(
          notify,
          t,
          { saved: false, path: null, via: "desktop", ...outcome },
          { successMessage, errorMessage },
        );
      } else {
        notify?.error(errorMessage, { key: "document-export" });
      }
    };
    try {
      const result = action();
      if (result && typeof result === "object" && "then" in result) {
        setBusy(true);
        void Promise.resolve(result)
          .then(finish)
          .catch(finishError)
          .finally(() => {
            setBusy(false);
          });
      } else {
        finish(result);
      }
    } catch (error) {
      finishError(error);
    }
  };

  const handlePrintAction = () => {
    if (onPrint) {
      runExportAction(onPrint, t("已导出 PDF 文档"), t("PDF 导出失败，请稍后重试。"), {
        silentOnUndefined: true,
      });
      return;
    }
    setOpen(false);
    triggerRef.current?.focus();
    window.requestAnimationFrame(() => window.print());
  };

  return (
    <div className="document-export-menu" ref={wrapRef} onBlur={handleWrapBlur}>
      <Button
        ref={triggerRef}
        className={`document-export-menu__trigger${open ? " is-open" : ""}`}
        size="compact"
        variant="quiet"
        disabled={busy}
        aria-busy={busy || undefined}
        aria-controls={menuId}
        aria-haspopup="menu"
        aria-expanded={open}
        trailingIcon={<ChevronDown size={13} aria-hidden="true" className="document-export-menu__chevron" />}
        onKeyDown={handleTriggerKeyDown}
        onClick={() => {
          if (open) setOpen(false);
          else openMenu(null);
        }}
      >
        {busy ? t("导出中…") : t("导出")}
      </Button>
      <OverlayPresence open={open}>
        <div
          id={menuId}
          ref={panelRef}
          tabIndex={-1}
          className={`document-export-menu__panel${alignLeft ? " document-export-menu__panel--align-left" : ""}`}
          data-overlay-surface=""
          role="menu"
          aria-label={menuLabel ?? t("导出文档")}
          onKeyDown={handleMenuKeyDown}
        >
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            className="document-export-menu__item"
            onClick={() => runExportAction(onExportHtml, t("已导出 HTML 独立文档"), t("HTML 导出失败，请稍后重试。"))}
          >
            <strong>{t("HTML 独立文档 (.html)")}</strong>
            <span>{t("离线自包含，保留双栏版式与图表")}</span>
          </button>
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            className="document-export-menu__item"
            onClick={() =>
              runExportAction(onExportMarkdown, t("已导出 Markdown 文档"), t("Markdown 导出失败，请稍后重试。"))
            }
          >
            <strong>{t("Markdown 文档 (.md)")}</strong>
            <span>{t("结构化纯文本，便于归档与引用")}</span>
          </button>
          <div className="document-export-menu__divider" role="separator" />
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            className="document-export-menu__item"
            onClick={handlePrintAction}
          >
            <strong>{t("打印 / 存为 PDF")}</strong>
            <span>{t("按纸面单栏排版，保留完整中文字重")}</span>
          </button>
        </div>
      </OverlayPresence>
    </div>
  );
}
