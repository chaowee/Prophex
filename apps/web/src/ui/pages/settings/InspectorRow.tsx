import type { ReactNode } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";

/** 设置面板里「标签 ↔ 值」那一行；值既可以是字符串，也可以是拼好的片段。文案在渲染点过 t()。 */
export function InspectorRow({ label, value }: { label: string; value: ReactNode }) {
  const t = useT();
  return (
    <div className="settings-inspector-row">
      <strong>{t(label)}</strong>
      <span className="settings-inspector-row__value">{typeof value === "string" ? t(value) : value}</span>
    </div>
  );
}
