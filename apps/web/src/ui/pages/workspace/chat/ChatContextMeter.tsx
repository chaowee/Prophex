/** 输入框旁的上下文容量环 + 弹层。
 *
 * 只在 provider 报过 usage、且 model 与当前会话模型一致时显示；没有数据就隐藏，不显示 0%。
 * 总量/百分比是 provider prompt_tokens；分类是启发式，数字前带 `~`。
 */

import { useEffect, useRef, useState } from "react";

import { currentUiLanguage, tWarn, useT } from "@/ui/lib/i18n/ui-language";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";

const RADIUS = 5.5;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

const ROWS = [
  // label 是 zh 键；渲染点过 t()。
  { key: "system_tokens", label: "系统提示词", swatchClass: "chat-context-meter__swatch--system" },
  { key: "tools_tokens", label: "工具 schema", swatchClass: "chat-context-meter__swatch--tools" },
  { key: "message_tokens", label: "消息", swatchClass: "chat-context-meter__swatch--message" },
  { key: "other_tokens", label: "其他", swatchClass: "chat-context-meter__swatch--other" },
] as const;

function compact(value: number): string {
  if (currentUiLanguage() === "en-US") {
    return value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : Math.round(value).toLocaleString("en-US");
  }
  if (value >= 10_000) return tWarn("{value}万", { value: (value / 10_000).toFixed(1) });
  return Math.round(value).toLocaleString("zh-CN");
}

export function ChatContextMeter({
  context,
  model,
  forceCloseSignal = 0,
  onOpen,
}: {
  context: ChatContextUsage | null;
  model: string;
  forceCloseSignal?: number;
  onOpen?: () => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLSpanElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const available = context !== null && context.model === model;

  useEffect(() => {
    if (!available && open) setOpen(false);
  }, [available, open]);

  useEffect(() => {
    if (forceCloseSignal > 0) setOpen(false);
  }, [forceCloseSignal]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (rootRef.current?.contains(event.target as Node) || panelRef.current?.contains(event.target as Node)) {
        return;
      }
      setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const root = rootRef.current;
      const scope = root?.closest(".chat-panel") ?? root;
      const active = document.activeElement;
      const targetInScope = event.target instanceof Node && scope !== null && scope.contains(event.target);
      const focusInScope = active !== null && scope !== null && scope.contains(active);
      if (!focusInScope && !targetInScope) return;
      event.preventDefault();
      setOpen(false);
      triggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [open]);

  if (context === null || !available) return null;
  const breakdown = context.breakdown;
  const totalBreakdown =
    breakdown.system_tokens + breakdown.tools_tokens + breakdown.message_tokens + breakdown.other_tokens;

  return (
    <span ref={rootRef} className="chat-context-meter">
      <button
        ref={triggerRef}
        type="button"
        className="chat-context-meter__trigger"
        aria-label={t("上下文容量 {percent}%", { percent: context.percent })}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={(event) => {
          event.currentTarget.focus();
          setOpen((value) => {
            const next = !value;
            if (next) onOpen?.();
            return next;
          });
        }}
      >
        <svg viewBox="0 0 14 14" width="14" height="14" aria-hidden>
          <circle
            cx="7"
            cy="7"
            r={RADIUS}
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            className="chat-context-meter__track"
          />
          <circle
            cx="7"
            cy="7"
            r={RADIUS}
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            className="chat-context-meter__fill"
            strokeDasharray={`${(CIRCUMFERENCE * context.percent) / 100} ${CIRCUMFERENCE}`}
            transform="rotate(-90 7 7)"
          />
        </svg>
        <span>{context.percent}%</span>
      </button>
      <OverlayPresence open={open}>
        {open ? (
          <div
            ref={panelRef}
            role="dialog"
            aria-label={t("上下文容量")}
            data-chat-inner-layer="true"
            data-overlay-surface=""
            className="chat-context-meter__panel"
          >
            <div className="chat-context-meter__head">
              <span className="chat-context-meter__title">{t("上下文容量")}</span>
              <span className="chat-context-meter__count">
                {`~${compact(context.projected_tokens)} / ${compact(context.context_window)}`}
              </span>
            </div>
            <div className="chat-context-meter__bar">
              {ROWS.map((row) => {
                const width = totalBreakdown === 0 ? 0 : (context.percent * breakdown[row.key]) / totalBreakdown;
                return width > 0 ? (
                  <span
                    key={row.key}
                    className={`chat-context-meter__segment ${row.swatchClass}`}
                    style={{ width: `${width}%` }}
                  />
                ) : null;
              })}
            </div>
            <dl className="chat-context-meter__list">
              {ROWS.map((row) => (
                <div key={row.key} className="chat-context-meter__row">
                  <dt className="chat-context-meter__label">
                    <span className={`chat-context-meter__dot ${row.swatchClass}`} aria-hidden />
                    {t(row.label)}
                  </dt>
                  <dd className="chat-context-meter__value">{`~${compact(breakdown[row.key])}`}</dd>
                </div>
              ))}
            </dl>
            <div className="chat-context-meter__foot">
              <span className="chat-context-meter__label">{t("会话平均缓存命中")}</span>
              <span className="chat-context-meter__value">
                {context.cache_hit_pct === null ? "—" : `${context.cache_hit_pct.toFixed(1)}%`}
              </span>
            </div>
          </div>
        ) : null}
      </OverlayPresence>
    </span>
  );
}
