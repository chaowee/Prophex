import { useCallback, useEffect, useRef, useState } from "react";

import type { AppMode } from "./app-mode";

/**
 * 从设置页切走时的最后一道闸：设置页上报「有未保存的更改」之后，任何离开 settings 的
 * mode 切换（含点击左侧自选标的）与浏览器关闭/刷新先被拦下，经确认才放行——没有这道闸，
 * 打到一半的密钥与数值草稿会在切换的瞬间静默消失。设置页内的分栏切换不经过这里，不受影响。
 */
export function useSettingsLeaveGuard({ mode, setMode }: { mode: AppMode; setMode: (mode: AppMode) => void }) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [pendingMode, setPendingMode] = useState<AppMode>("workspace");
  const [isDirty, setIsDirty] = useState(false);
  const [isMutating, setIsMutating] = useState(false);
  const dirtyRef = useRef(false);
  const mutatingRef = useRef(false);
  const pendingProceedRef = useRef<(() => void) | null>(null);

  /** 设置页只在「有/没有未保存更改」越过布尔边界时上报，这里只存最新事实。 */
  const setSettingsDirty = useCallback((dirty: boolean) => {
    dirtyRef.current = dirty;
    setIsDirty(dirty);
  }, []);

  /** 设置页写请求（保存/重置/清除密钥）在飞时上报，防止在途写操作完成前误走丢弃离开。 */
  const setSettingsMutating = useCallback((mutating: boolean) => {
    mutatingRef.current = mutating;
    setIsMutating(mutating);
  }, []);

  useEffect(() => {
    if (!isMutating && !isDirty && dialogOpen) {
      pendingProceedRef.current = null;
      setDialogOpen(false);
    }
  }, [dialogOpen, isDirty, isMutating]);

  useEffect(() => {
    if (mode !== "settings" || (!isDirty && !isMutating)) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
    };
  }, [isDirty, isMutating, mode]);

  /** 所有离开 settings 的切换入口：该拦的拦下并记住要去哪及伴随动作，不该拦的直接放行。 */
  const requestMode = useCallback(
    (next: AppMode, onProceed?: () => void) => {
      if (mode !== "settings" || next === "settings" || (!dirtyRef.current && !mutatingRef.current)) {
        onProceed?.();
        setMode(next);
        return;
      }
      pendingProceedRef.current = onProceed ?? null;
      setPendingMode(next);
      setDialogOpen(true);
    },
    [mode, setMode],
  );

  const stay = useCallback(() => {
    if (mutatingRef.current) return;
    pendingProceedRef.current = null;
    setDialogOpen(false);
  }, []);

  /** 丢弃更改并离开：写请求在飞时禁止放行；离开后草稿不复存在，「脏」也随之结束。 */
  const discardAndLeave = useCallback(() => {
    if (mutatingRef.current) return;
    const proceed = pendingProceedRef.current;
    pendingProceedRef.current = null;
    dirtyRef.current = false;
    setIsDirty(false);
    setDialogOpen(false);
    proceed?.();
    setMode(pendingMode);
  }, [pendingMode, setMode]);

  return {
    dialogOpen,
    discardAndLeave,
    isMutating,
    pendingMode,
    requestMode,
    setSettingsDirty,
    setSettingsMutating,
    stay,
  };
}
