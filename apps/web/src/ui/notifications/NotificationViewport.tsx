import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { createPortal } from "react-dom";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { motionDurationMs } from "@/ui/lib/motion";

import { useNotificationState, useNotify, type NotificationItem } from "./notification-contract";

const EXIT_GRACE_MS = 20;
const FALLBACK_EXIT_MS = 160;

function NotificationCard({ item, closing }: { item: NotificationItem; closing: boolean }) {
  const { dismiss } = useNotify();
  const t = useT();

  useEffect(() => {
    if (closing || item.dismissAfterMs === null) return;
    const timer = window.setTimeout(() => dismiss(item.id), item.dismissAfterMs);
    return () => window.clearTimeout(timer);
  }, [closing, dismiss, item.dismissAfterMs, item.id, item.message, item.revision, item.tone]);

  return (
    <div
      aria-label={item.tone === "error" ? t("错误通知") : t("成功通知")}
      className={`notification-card notification-card--${item.tone}`}
      data-state={closing ? "closed" : "open"}
      data-testid="notification-card"
      role="group"
    >
      {/* 消息是调用方组的 zh 文案：渲染时统一过 t()——静态短语查词典，
          动态句子由调用方用 {name} 模板组（缺键原样透出中文，不编翻译）。 */}
      <p className="notification-card__message type-body-xs" title={item.title}>
        {formatErrorFact(item.message)}
      </p>
      <button
        aria-label={t("关闭通知")}
        className="notification-card__close"
        onClick={() => dismiss(item.id)}
        type="button"
      >
        <X aria-hidden="true" size={14} strokeWidth={2} />
      </button>
    </div>
  );
}

export function NotificationViewport() {
  const { announcement, items } = useNotificationState();
  const t = useT();
  const [exiting, setExiting] = useState<NotificationItem[]>([]);
  const previousItemsRef = useRef<NotificationItem[]>(items);
  const exitTimersRef = useRef(new Map<string, number>());

  useEffect(() => {
    const previous = previousItemsRef.current;
    previousItemsRef.current = items;
    const currentIds = new Set(items.map((item) => item.id));
    const removed = previous.filter((item) => !currentIds.has(item.id));
    if (removed.length === 0) return;
    setExiting((current) => {
      const known = new Set(current.map((item) => item.id));
      return [...current, ...removed.filter((item) => !known.has(item.id))];
    });
  }, [items]);

  useEffect(() => {
    const duration =
      motionDurationMs(document.documentElement, "--motion-duration-linger", FALLBACK_EXIT_MS) + EXIT_GRACE_MS;
    for (const item of exiting) {
      if (exitTimersRef.current.has(item.id)) continue;
      const timer = window.setTimeout(() => {
        exitTimersRef.current.delete(item.id);
        setExiting((current) => current.filter((entry) => entry.id !== item.id));
      }, duration);
      exitTimersRef.current.set(item.id, timer);
    }
  }, [exiting]);

  useEffect(
    () => () => {
      for (const timer of exitTimersRef.current.values()) window.clearTimeout(timer);
      exitTimersRef.current.clear();
    },
    [],
  );

  if (typeof document === "undefined") return null;
  const exitingIds = new Set(exiting.map((item) => item.id));
  const visible = [...items, ...exiting].sort((left, right) => {
    if (left.tone !== right.tone) return left.tone === "error" ? -1 : 1;
    return left.createdAt - right.createdAt;
  });

  return createPortal(
    <>
      <div aria-label={t("通知")} className="notification-viewport">
        {visible.map((item) => (
          <NotificationCard closing={exitingIds.has(item.id)} item={item} key={item.id} />
        ))}
      </div>
      <div aria-atomic="true" aria-live={announcement?.tone === "error" ? "assertive" : "polite"} className="sr-only">
        {announcement ? formatErrorFact(announcement.message) : ""}
      </div>
    </>,
    document.body,
  );
}
