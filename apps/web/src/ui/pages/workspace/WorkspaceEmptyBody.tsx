import type { ReactNode } from "react";

interface WorkspaceEmptyBodyProps {
  icon: ReactNode;
  title: string;
  detail: string;
  /** 例如 `BTCUSDT · 1d`：明确这块空白属于哪个标的/周期。 */
  context?: string | null;
  /** 真实数据的一行补充（如最近报告）；没有就不占位。 */
  meta?: string | null;
  /** 可执行动作；没有动作时整行不渲染。 */
  actions?: ReactNode;
}

/**
 * 中栏白卡里的空态主体：图标 + 上下文 + 标题 + 说明 + 可选真实数据 + 动作。
 *
 * 状态条负责“发生了什么”，这里负责“这块区域是什么、现在能做什么”；两者不重复标题。
 */
export function WorkspaceEmptyBody({
  icon,
  title,
  detail,
  context = null,
  meta = null,
  actions = null,
}: WorkspaceEmptyBodyProps) {
  return (
    <div className="workspace-empty-body">
      <div className="workspace-empty-body__icon" aria-hidden="true">
        {icon}
      </div>
      {context ? <span className="workspace-empty-body__context">{context}</span> : null}
      <h2 className="workspace-empty-body__title">{title}</h2>
      <p className="workspace-empty-body__detail">{detail}</p>
      {meta ? <p className="workspace-empty-body__meta">{meta}</p> : null}
      {actions ? <div className="workspace-empty-body__actions">{actions}</div> : null}
    </div>
  );
}
