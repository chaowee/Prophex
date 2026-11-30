import { useT } from "@/ui/lib/i18n/ui-language";
import { ConfirmDialog } from "@/ui/primitives/confirm";

/**
 * 「离开设置页」确认框：与设置页自己的危险确认框同一形态。
 * 它描述的是同一件事的后果——离开即丢失未保存的修改。
 */
export function SettingsLeaveDialog({
  busy = false,
  onDiscard,
  onStay,
  open,
}: {
  busy?: boolean;
  onDiscard: () => void;
  onStay: () => void;
  open: boolean;
}) {
  const t = useT();
  return (
    <ConfirmDialog
      busy={busy}
      busyLabel={t("处理中…")}
      cancelLabel={t("留在设置页")}
      confirmLabel={t("丢弃更改并离开")}
      description={t("离开设置页会丢失未保存的修改；要保留它们，先在这一页点保存。")}
      onClose={onStay}
      onConfirm={onDiscard}
      open={open}
      title={t("有未保存的更改")}
    />
  );
}
