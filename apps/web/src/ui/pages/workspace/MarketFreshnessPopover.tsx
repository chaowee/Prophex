import { useEffect, useRef, type RefObject } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import type { MarketFreshnessPopoverContent } from "./market-freshness";

interface MarketFreshnessPopoverProps {
  popover: MarketFreshnessPopoverContent;
  canRetryMarket: boolean;
  retryBusy: boolean;
  onRetryMarket: () => void;
  onClose: () => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
}

/**
 * 顶栏新鲜度警告态的按需排障浮层。
 *
 * 平时不占画布面积、不增加顶栏固定高度；点击状态词后直接列出当前网关实测出口
 * （直连 vs 系统代理地址）、具体阻断成因与「重读代理并重试」闭环。
 */
export function MarketFreshnessPopover({
  popover,
  canRetryMarket,
  retryBusy,
  onRetryMarket,
  onClose,
  triggerRef,
}: MarketFreshnessPopoverProps) {
  const t = useT();
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    rootRef.current?.focus();
    const handlePointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (!target) return;
      if (rootRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      onClose();
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      onClose();
      triggerRef.current?.focus();
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown, true);
    };
  }, [onClose, triggerRef]);

  return (
    <div
      aria-label={t("行情连接排障")}
      className="market-freshness-popover"
      data-overlay-surface=""
      data-testid="market-freshness-popover"
      ref={rootRef}
      role="dialog"
      tabIndex={-1}
    >
      <p className="market-freshness-popover__headline">{popover.headline}</p>
      {popover.egressLabel || popover.updatedClockTime ? (
        <dl className="market-freshness-popover__meta">
          {popover.egressLabel ? (
            <div className="market-freshness-popover__meta-row">
              <dt>{t("当前出口")}</dt>
              <dd>{popover.egressLabel}</dd>
            </div>
          ) : null}
          {popover.updatedClockTime ? (
            <div className="market-freshness-popover__meta-row">
              <dt>{t("最近读取")}</dt>
              <dd>{popover.updatedClockTime}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      <p className="market-freshness-popover__guidance">{popover.guidance}</p>
      {canRetryMarket ? (
        <div className="market-freshness-popover__actions">
          <Button data-testid="popover-retry-market" disabled={retryBusy} onClick={onRetryMarket} size="dense">
            {retryBusy ? t("重试中") : t("重读代理并重试")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
