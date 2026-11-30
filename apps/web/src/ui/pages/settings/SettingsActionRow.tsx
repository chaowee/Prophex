import type { ReactNode } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";

/** 「说明在左、动作在右」那一行；没有动作时右侧留空。字符串键在渲染点统一过 t()，节点原样承载动态/服务端文本。 */
export function SettingsActionRow({
  action,
  description,
  title,
}: {
  action: ReactNode;
  description?: ReactNode;
  title: string;
}) {
  const t = useT();
  return (
    <div className="settings-action-row">
      <div className="settings-action-row__meta">
        <strong>{t(title)}</strong>
        {description === undefined ? null : (
          <span>{typeof description === "string" ? t(description) : description}</span>
        )}
      </div>
      {action}
    </div>
  );
}
