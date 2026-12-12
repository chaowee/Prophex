import type { ReactNode } from "react";
import { ChevronLeft } from "lucide-react";

/** 右栏的通用空态：图标 + 标题 + 说明 + 可选方向提示；与报告空态同一套语法。 */
export function ResearchEmptyState({
  title,
  detail,
  icon = null,
  hint = null,
  action = null,
}: {
  title: string;
  detail: string;
  icon?: ReactNode;
  hint?: string | null;
  action?: ReactNode;
}) {
  return (
    <div className="workspace-research-empty" role="status">
      {icon ? (
        <div className="workspace-research-empty__icon" aria-hidden="true">
          {icon}
        </div>
      ) : null}
      <h3>{title}</h3>
      <p>{detail}</p>
      {action ? <div className="workspace-research-empty__action">{action}</div> : null}
      {hint ? (
        <p className="workspace-research-empty__hint">
          <ChevronLeft size={12} aria-hidden="true" />
          {hint}
        </p>
      ) : null}
    </div>
  );
}
