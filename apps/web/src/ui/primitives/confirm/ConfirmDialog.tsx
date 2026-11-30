import { useRef, type RefObject } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { Modal } from "@/ui/primitives/modal/Modal";

export type ConfirmDialogDetail = {
  label: string;
  value: string;
};

type ConfirmDialogProps = {
  open: boolean;
  title: string;
  description: string;
  details?: readonly ConfirmDialogDetail[];
  confirmLabel: string;
  busyLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
  returnFocusRef?: RefObject<HTMLElement | null>;
  onAfterClose?: () => void;
};

/**
 * 重操作的统一确认框：销毁结果、全局设置、批量动作。
 *
 * 焦点默认在「取消」；`busy` 时关闭键和 Escape/遮罩都真的失效；失败由父层决定框是否继续开，
 * 组件自己不吞异常、不把「点过确认」当成「已经成功」。
 */
export function ConfirmDialog({
  open,
  title,
  description,
  details = [],
  confirmLabel,
  busyLabel,
  cancelLabel,
  busy = false,
  onConfirm,
  onClose,
  returnFocusRef,
  onAfterClose,
}: ConfirmDialogProps) {
  const t = useT();
  const cancelRef = useRef<HTMLButtonElement>(null);

  return (
    <Modal
      closeDisabled={busy}
      description={description}
      dismissible={!busy}
      footer={
        <>
          <Button ref={cancelRef} disabled={busy} onClick={onClose} size="compact" variant="quiet">
            {cancelLabel ?? t("取消")}
          </Button>
          <Button
            aria-busy={busy || undefined}
            disabled={busy}
            onClick={onConfirm}
            size="compact"
            variant="danger-ghost"
          >
            {busy ? (busyLabel ?? t("处理中…")) : confirmLabel}
          </Button>
        </>
      }
      initialFocusRef={cancelRef}
      onAfterClose={onAfterClose}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
      open={open}
      returnFocusRef={returnFocusRef}
      title={title}
      width="narrow"
    >
      {details.length > 0 ? (
        <dl className="confirm-dialog__details">
          {details.map((detail) => (
            <div className="confirm-dialog__detail" key={`${detail.label}:${detail.value}`}>
              <dt>{detail.label}</dt>
              <dd>{detail.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </Modal>
  );
}
