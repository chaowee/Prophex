/**
 * 会话页签条：新建 / 切换 / 关闭页签 / 全部会话 / 收起。
 *
 * 页签是工作集：`×` 只移出工作集，不删服务端会话；删除在会话库里做二次确认。
 * 空白草稿页签的 ID 是客户端预分配的未来 session_id；`+` 只打开/激活它，
 * 不建服务端会话。关闭按钮是页签按钮的兄弟节点；关闭任意页签后焦点
 * 落到相邻页签，关最后一个时优先落到面板补出的新草稿页签。
 */

import { ChevronDown, PanelRightClose, Plus, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { prefersReducedMotion } from "@/ui/lib/motion";
import { useFlip } from "@/ui/lib/use-flip";
import { Button } from "@/ui/primitives/button";
import { IconButton } from "@/ui/primitives/icon-button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

import type { ChatTab } from "./chat-tab-types";

const NEW_FOCUS = "new";

export function ChatSessionTabs({
  tabs,
  activeTabId,
  libraryOpen,
  onActivate,
  onCloseTab,
  onNew,
  onToggleLibrary,
  onCollapse,
  focusSessionId = null,
  onFocusHandled,
}: {
  tabs: ChatTab[];
  activeTabId: string | null;
  libraryOpen: boolean;
  onActivate: (tabId: string) => void;
  onCloseTab: (tabId: string) => void;
  onNew: () => void;
  onToggleLibrary: () => void;
  onCollapse: () => void;
  /** 从会话库打开会话后，把焦点送到对应页签（页签 ID 与会话 ID 相同）。 */
  focusSessionId?: string | null;
  onFocusHandled?: () => void;
}) {
  const t = useT();
  const tabListRef = useRef<HTMLDivElement | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const newButtonRef = useRef<HTMLButtonElement | null>(null);
  const pendingFocusRef = useRef<string | null>(null);
  const overflowRef = useRef<HTMLDivElement | null>(null);
  const overflowTriggerRef = useRef<HTMLButtonElement | null>(null);
  const overflowMenuRef = useRef<HTMLDivElement | null>(null);
  const [scrollEdges, setScrollEdges] = useState({ start: false, end: false });
  const [overflowOpen, setOverflowOpen] = useState(false);
  const overflowing = scrollEdges.start || scrollEdges.end;

  useFlip(
    tabListRef,
    tabs.map((tab) => tab.id).join(","),
    ".chat-session-tab",
    (node) => node.dataset.sessionId ?? "",
    "",
    "x",
  );

  useEffect(() => {
    if (focusSessionId === null) return;
    tabRefs.current[focusSessionId]?.focus();
    onFocusHandled?.();
  }, [focusSessionId, onFocusHandled]);

  useEffect(() => {
    if (activeTabId === null) return;
    const element = tabRefs.current[activeTabId];
    if (element && typeof element.scrollIntoView === "function") {
      element.scrollIntoView({
        block: "nearest",
        inline: "nearest",
        behavior: prefersReducedMotion() ? "auto" : "smooth",
      });
    }
  }, [activeTabId, tabs.length]);

  const updateScrollEdges = useCallback(() => {
    const element = tabListRef.current;
    if (element === null) return;
    const start = element.scrollLeft > 1;
    const end = element.scrollLeft < element.scrollWidth - element.clientWidth - 1;
    setScrollEdges((current) => (current.start === start && current.end === end ? current : { start, end }));
  }, []);

  useEffect(() => {
    const element = tabListRef.current;
    if (element === null) return;
    updateScrollEdges();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", updateScrollEdges);
      return () => window.removeEventListener("resize", updateScrollEdges);
    }
    const observer = new ResizeObserver(updateScrollEdges);
    observer.observe(element);
    return () => observer.disconnect();
  }, [tabs.length, updateScrollEdges]);

  // 纵向滚轮在页签条上转成横向：否则鼠标用户只能拖隐藏滚动条或开菜单。
  useEffect(() => {
    const element = tabListRef.current;
    if (element === null) return;
    const onWheel = (event: WheelEvent) => {
      if (event.deltaY === 0) return;
      if (element.scrollWidth <= element.clientWidth + 1) return;
      const scale = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? element.clientWidth : 1;
      event.preventDefault();
      element.scrollBy({
        left:
          event.deltaX !== 0
            ? event.deltaX * scale
            : Math.sign(event.deltaY) * Math.min(Math.abs(event.deltaY) * scale, 60),
        behavior: "auto",
      });
    };
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, []);

  useEffect(() => {
    if (!overflowOpen) return;
    const menuItems = overflowMenuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]');
    if (menuItems && menuItems.length > 0) {
      const activeItem = overflowMenuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"].is-active');
      (activeItem ?? menuItems[0])?.focus();
    }
    const onPointerDown = (event: PointerEvent) => {
      const root = overflowRef.current;
      if (root !== null && event.target instanceof Node && root.contains(event.target)) return;
      setOverflowOpen(false);
    };
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const root = overflowRef.current;
      const scope = root?.closest(".chat-panel") ?? root;
      const active = document.activeElement;
      const targetInScope = event.target instanceof Node && scope !== null && scope.contains(event.target);
      const focusInScope = active !== null && scope !== null && scope.contains(active);
      if (!focusInScope && !targetInScope) return;
      event.preventDefault();
      setOverflowOpen(false);
      overflowTriggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [overflowOpen]);

  // 关闭任意页签后，焦点落到相邻页签；全部关掉时落到「新建」。
  // 面板在关最后一个页签时会同批补一张草稿页签，此时焦点应落到那张新页签。
  useEffect(() => {
    const pending = pendingFocusRef.current;
    if (pending === null) return;
    pendingFocusRef.current = null;
    if (pending === NEW_FOCUS) {
      const fallback = tabs.find((tab) => tab.id === activeTabId) ?? tabs[0];
      if (fallback !== undefined) tabRefs.current[fallback.id]?.focus();
      else newButtonRef.current?.focus();
      return;
    }
    const target = tabRefs.current[pending];
    if (target) target.focus();
    else newButtonRef.current?.focus();
  }, [activeTabId, tabs]);

  const handleClose = (index: number) => {
    const tab = tabs[index];
    if (tab === undefined) return;
    pendingFocusRef.current = tabs[index + 1]?.id ?? tabs[index - 1]?.id ?? NEW_FOCUS;
    onCloseTab(tab.id);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const length = tabs.length;
    if (length === 0) return;
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % length;
    else if (event.key === "ArrowLeft") nextIndex = (index - 1 + length) % length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    const next = tabs[nextIndex];
    if (next === undefined) return;
    tabRefs.current[next.id]?.focus();
    onActivate(next.id);
  };

  return (
    <div className="chat-panel__head">
      <div className="chat-panel__tabs-group">
        <div
          ref={tabListRef}
          className="chat-session-tabs"
          data-scroll={
            scrollEdges.start ? (scrollEdges.end ? "start end" : "start") : scrollEdges.end ? "end" : undefined
          }
          role="tablist"
          aria-label={t("会话页签")}
          onScroll={updateScrollEdges}
        >
          {tabs.map((tab, index) => {
            const active = tab.id === activeTabId;
            return (
              <div
                className={`chat-session-tab${active ? " is-active" : ""}`}
                data-session-id={tab.id}
                key={tab.id}
                role="presentation"
              >
                <button
                  ref={(element) => {
                    tabRefs.current[tab.id] = element;
                  }}
                  type="button"
                  role="tab"
                  aria-controls="workspace-chat-session-panel"
                  aria-selected={active}
                  className="chat-session-tab__label"
                  id={`workspace-chat-session-tab-${tab.id}`}
                  tabIndex={active ? 0 : -1}
                  title={tab.title}
                  onClick={() => onActivate(tab.id)}
                  onKeyDown={(event) => handleKeyDown(event, index)}
                >
                  {tab.title}
                </button>
                <IconButton
                  className="chat-session-tab__close"
                  icon={<X />}
                  label={
                    tab.kind === "draft"
                      ? t("关闭页签「新会话」")
                      : t("关闭页签「{title}」，不会删除会话", { title: tab.title })
                  }
                  size="chip"
                  tabIndex={active ? 0 : -1}
                  variant="subtle"
                  onClick={() => handleClose(index)}
                />
              </div>
            );
          })}
        </div>
        {overflowing ? (
          <div
            className="chat-session-overflow"
            data-chat-inner-layer={overflowOpen ? "true" : undefined}
            ref={overflowRef}
          >
            <IconButton
              ref={overflowTriggerRef}
              aria-expanded={overflowOpen}
              aria-haspopup="menu"
              icon={<ChevronDown />}
              label={t("更多会话")}
              size="dense"
              variant="subtle"
              onClick={() => setOverflowOpen((current) => !current)}
            />
            <OverlayPresence open={overflowOpen}>
              {overflowOpen ? (
                <div
                  ref={overflowMenuRef}
                  className="chat-session-overflow__menu"
                  data-overlay-surface=""
                  role="menu"
                  tabIndex={-1}
                  onKeyDown={(event) => {
                    const items = Array.from(
                      overflowMenuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [],
                    );
                    if (items.length === 0) return;
                    const currentIndex = items.indexOf(document.activeElement as HTMLButtonElement);
                    if (event.key === "ArrowDown") {
                      event.preventDefault();
                      items[(currentIndex + 1) % items.length]?.focus();
                    } else if (event.key === "ArrowUp") {
                      event.preventDefault();
                      items[(currentIndex - 1 + items.length) % items.length]?.focus();
                    } else if (event.key === "Home") {
                      event.preventDefault();
                      items[0]?.focus();
                    } else if (event.key === "End") {
                      event.preventDefault();
                      items[items.length - 1]?.focus();
                    }
                  }}
                >
                  {tabs.map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      role="menuitem"
                      className={`chat-session-overflow__item${tab.id === activeTabId ? " is-active" : ""}`}
                      onClick={() => {
                        setOverflowOpen(false);
                        onActivate(tab.id);
                      }}
                    >
                      {tab.title}
                    </button>
                  ))}
                </div>
              ) : null}
            </OverlayPresence>
          </div>
        ) : null}
        <IconButton
          ref={newButtonRef}
          icon={<Plus />}
          label={t("新建会话")}
          size="dense"
          variant="subtle"
          onClick={onNew}
        />
      </div>
      <div className="chat-panel__head-actions">
        <Button
          aria-controls="workspace-chat-session-library"
          aria-expanded={libraryOpen}
          variant={libraryOpen ? "solid" : "quiet"}
          size="dense"
          onClick={onToggleLibrary}
        >
          {libraryOpen ? t("返回会话") : t("全部会话")}
        </Button>
        <IconButton icon={<PanelRightClose />} label={t("收起")} size="dense" variant="subtle" onClick={onCollapse} />
      </div>
    </div>
  );
}
