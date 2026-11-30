import type { ReactNode } from "react";

import type { WorkspaceTaskStatus } from "@/ui/streams/task-status-context";
import { NotificationTestWrapper } from "@/ui/notifications/notification-test-wrapper";
import { createTaskStatusWrapper } from "./task-status-test-helper";

/** useWorkspaceController 测试：任务状态上下文 + 全局通知上下文/视口。 */
export function createControllerTestWrapper(onStatusChange?: (status: WorkspaceTaskStatus) => void) {
  const TaskStatusWrapper = createTaskStatusWrapper(onStatusChange);
  return function ControllerTestWrapper({ children }: { children: ReactNode }) {
    return (
      <NotificationTestWrapper>
        <TaskStatusWrapper>{children}</TaskStatusWrapper>
      </NotificationTestWrapper>
    );
  };
}
