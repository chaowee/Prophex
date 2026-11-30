/** 输入框旁的上下文容量环 + 弹层。
 *
 * 只在 provider 报过 usage、且 model 与当前会话模型一致时显示；没有数据就隐藏，不显示 0%。
 * 总量/百分比是 provider prompt_tokens；分类是启发式，数字前带 `~`。
 */

import { useEffect, useRef, useState } from "react";

import { currentUiLanguage, tWarn, useT } from "@/ui/lib/i18n/ui-language";
import type { ChatContextUsage } from "./chat-context-types";

const RADIUS = 5.5;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

const ROWS = [
  // label 是 zh 键；渲染点过 t()。
  { key: "system_tokens", label: "系统提示词", color: "bg-[var(--ink-active)]" },
  { key: "tools_tokens", label: "工具 schema", color: "bg-[var(--accent-brand)]" },
  { key: "message_tokens", label: "消息", color: "bg-[var(--ink-hover)]" },
  { key: "other_tokens", label: "其他", color: "bg-[var(--border-subtle)]" },
] as const;

function compact(value: number): string {
  if (currentUiLanguage() === "en-US") {
    return value >= 10_000 ? `${(value / 1000).toFixed(1)}k` : Math.round(value).toLocaleString("en-US");
  }
  if (value >= 10_000) return tWarn("{value}万", { value: (value / 10_000).toFixed(1) });
  return Math.round(value).toLocaleString("zh-CN");
}

export function ChatContextMeter({ context, model }: { context: ChatContextUsage | null; model: string }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLSpanElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const available = context !== null && context.model === model;

  useEffect(() => {
    if (!available && open) setOpen(false);
  }, [available, open]);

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
    <span ref={rootRef} className="relative inline-flex">
      <button
        type="button"
        className="inline-flex h-[var(--control-height-dense)] items-center gap-1 rounded-[var(--radius-input)] px-1.5 type-label-sm text-text-secondary outline-none hover:bg-[var(--ink-hover)] focus-visible:shadow-[var(--shadow-focus-ring)]"
        aria-label={t("上下文容量 {percent}%", { percent: context.percent })}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={(event) => {
          event.currentTarget.focus();
          setOpen((value) => !value);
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
            className="text-text-quaternary"
          />
          <circle
            cx="7"
            cy="7"
            r={RADIUS}
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            className="text-accent-primary"
            strokeDasharray={`${(CIRCUMFERENCE * context.percent) / 100} ${CIRCUMFERENCE}`}
            transform="rotate(-90 7 7)"
          />
        </svg>
        <span>{context.percent}%</span>
      </button>
      {open ? (
        <div
          ref={panelRef}
          role="dialog"
          aria-label={t("上下文容量")}
          data-chat-inner-layer="true"
          className="absolute right-0 bottom-full z-50 mb-2 w-72 rounded-[var(--radius-card)] border border-border-subtle bg-[var(--color-popover)] p-3 shadow-[var(--shadow-lg)]"
        >
          <div className="flex items-baseline justify-between gap-2">
            <span className="type-title-sm text-text-primary">{t("上下文容量")}</span>
            <span className="type-label-sm text-text-tertiary">
              {`~${compact(context.projected_tokens)} / ${compact(context.context_window)}`}
            </span>
          </div>
          <div className="mt-2 flex h-1.5 overflow-hidden rounded-full bg-[var(--surface-control)]">
            {ROWS.map((row) => {
              const width = totalBreakdown === 0 ? 0 : (context.percent * breakdown[row.key]) / totalBreakdown;
              return width > 0 ? (
                <span key={row.key} className={`h-full ${row.color}`} style={{ width: `${width}%` }} />
              ) : null;
            })}
          </div>
          <dl className="mt-2 grid gap-1">
            {ROWS.map((row) => (
              <div key={row.key} className="flex items-center justify-between gap-2">
                <dt className="inline-flex items-center gap-1.5 type-label-sm text-text-secondary">
                  <span className={`h-1.5 w-1.5 rounded-full ${row.color}`} aria-hidden />
                  {t(row.label)}
                </dt>
                <dd className="type-label-sm text-text-tertiary">{`~${compact(breakdown[row.key])}`}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-2 flex items-center justify-between gap-2 border-t border-border-subtle pt-2">
            <span className="type-label-sm text-text-secondary">{t("会话平均缓存命中")}</span>
            <span className="type-label-sm text-text-tertiary">
              {context.cache_hit_pct === null ? "—" : `${context.cache_hit_pct.toFixed(1)}%`}
            </span>
          </div>
        </div>
      ) : null}
    </span>
  );
}
