import { useCallback, useRef, useState } from "react";
import type { ReactNode, SetStateAction } from "react";

import { TaskStatusContext, type WorkspaceTaskStatus } from "@/ui/streams/task-status-context";

export function createTaskStatusWrapper(onStatusChange?: (status: WorkspaceTaskStatus) => void) {
  return function TaskStatusWrapper({ children }: { children: ReactNode }) {
    const [status, setStatus] = useState<WorkspaceTaskStatus>("idle");
    const onChangeRef = useRef(onStatusChange);
    onChangeRef.current = onStatusChange;
    const handleSetStatus = useCallback((next: SetStateAction<WorkspaceTaskStatus>) => {
      setStatus((prev) => {
        const resolved = typeof next === "function" ? next(prev) : next;
        onChangeRef.current?.(resolved);
        return resolved;
      });
    }, []);
    return (
      <TaskStatusContext.Provider value={{ status, setStatus: handleSetStatus }}>{children}</TaskStatusContext.Provider>
    );
  };
}
