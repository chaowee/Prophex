import { useEffect, useId, useRef, type KeyboardEvent } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { cn } from "@/ui/utils";

type InlineConfirmProps = {
  id?: string;
  message: string;
  confirmLabel: string;
  busyLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  className?: string;
};

/**
 * 行内确认块：消息在上、动作在下，整体占满所在行的宽度。
 *
 * 它只能放在被操作行**之外**（行下全宽块），不能塞回同一横向动作行——那样一旦文案变长，
 * 标题又会被压缩。默认焦点是「取消」，不是危险确认；busy 时两个键都真的不可用。
 */
export function InlineConfirm({
  id,
  message,
  confirmLabel,
  busyLabel,
  cancelLabel,
  busy = false,
  onConfirm,
  onCancel,
  className,
}: InlineConfirmProps) {
  const t = useT();
  const messageId = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
  }, []);

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== "Escape" || busy) return;
    event.preventDefault();
    event.stopPropagation();
    onCancel();
  };

  return (
    <div aria-labelledby={messageId} className={cn("inline-confirm", className)} id={id} role="group">
      <p className="inline-confirm__message" id={messageId}>
        {message}
      </p>
      <div className="inline-confirm__actions">
        <Button
          ref={cancelRef}
          disabled={busy}
          onClick={onCancel}
          onKeyDown={handleKeyDown}
          size="dense"
          variant="quiet"
        >
          {cancelLabel ?? t("取消")}
        </Button>
        <Button
          aria-busy={busy || undefined}
          disabled={busy}
          onClick={onConfirm}
          onKeyDown={handleKeyDown}
          size="dense"
          variant="danger-ghost"
        >
          {busy ? (busyLabel ?? t("正在删除……")) : confirmLabel}
        </Button>
      </div>
    </div>
  );
}
