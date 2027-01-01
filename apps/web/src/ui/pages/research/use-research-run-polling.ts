import { useCallback, useEffect, useRef, useState } from "react";

import { GatewayRequestError, keyFact, type MessageFact } from "@/ui/lib/gateway-client";
import { useBackoffJobPoller } from "@/ui/lib/use-polling";

import {
  cancelResearchRun,
  getActiveResearchRun,
  isResearchRunTerminal,
  pollResearchRun,
  researchRunConflictRunId,
  startResearchRun,
} from "@/ui/domains/research/research-client";
import type { ResearchRunStartPayload } from "@/ui/domains/research/research-runtime-contract";
import type { ResearchRunStatusResponse } from "@/generated/gateway-response-contracts";

const RUN_POLL_BACKOFF_MS = [1_200, 3_000, 5_000] as const;

interface UseResearchRunPollingOptions {
  enabled?: boolean;
  onCompleted: (researchId: string) => void | Promise<void>;
  onAdopted?: (run: ResearchRunStatusResponse) => void;
  onErrorMessage: (message: MessageFact) => void;
  onStartError: (error: unknown) => void;
  onCancelError: (error: unknown) => void;
  onLost: () => void;
}

export function useResearchRunPolling(options: UseResearchRunPollingOptions) {
  const enabled = options.enabled ?? true;
  const [runStatus, setRunStatus] = useState<ResearchRunStatusResponse | null>(null);
  const [startingRun, setStartingRun] = useState(false);
  const [cancellingRun, setCancellingRun] = useState(false);
  const [pollError, setPollError] = useState(false);

  const handledTerminalIdRef = useRef<string | null>(null);
  const startingRef = useRef(false);
  const runStatusRef = useRef<ResearchRunStatusResponse | null>(null);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  runStatusRef.current = runStatus;

  const notifyTerminalOnce = useCallback((next: ResearchRunStatusResponse) => {
    if (handledTerminalIdRef.current === next.run_id) return;
    handledTerminalIdRef.current = next.run_id;
    if (next.status === "completed") {
      if (next.research_id) {
        void optionsRef.current.onCompleted(next.research_id);
      } else {
        optionsRef.current.onErrorMessage(next.error?.trim() || keyFact("研报生成已完成，但未返回研报编号。"));
      }
      return;
    }
    if (next.status === "failed") {
      optionsRef.current.onErrorMessage(next.error?.trim() || keyFact("研报生成失败。"));
    }
  }, []);

  const { mountedRef, startPolling, stopPolling } = useBackoffJobPoller<ResearchRunStatusResponse>({
    backoffMs: RUN_POLL_BACKOFF_MS,
    fetchJob: (runId, signal) => pollResearchRun(runId, signal),
    isTerminal: (next) => isResearchRunTerminal(next.status),
    onUpdate: setRunStatus,
    onTerminal: notifyTerminalOnce,
    onNotFound: () => {
      setRunStatus(null);
      optionsRef.current.onLost();
    },
    onPollErrorChange: setPollError,
  });

  // 挂载或网关恢复连接时自动探测并接管运行中的战略研究任务；卸载仅清定时器，绝不取消后台任务。
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void getActiveResearchRun({ signal: controller.signal })
      .then((active) => {
        if (!mountedRef.current || controller.signal.aborted || !active) return;
        setRunStatus(active);
        setPollError(false);
        if (!isResearchRunTerminal(active.status)) {
          startPolling(active.run_id);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || !mountedRef.current) return;
        if (error instanceof GatewayRequestError && error.status === 404) return;
      });
    return () => {
      controller.abort();
    };
  }, [enabled, mountedRef, startPolling]);

  const adoptRun = useCallback(
    (active: ResearchRunStatusResponse, notifyAdopted: boolean) => {
      setRunStatus(active);
      setPollError(false);
      if (notifyAdopted) optionsRef.current.onAdopted?.(active);
      if (isResearchRunTerminal(active.status)) {
        stopPolling();
        notifyTerminalOnce(active);
      } else {
        startPolling(active.run_id);
      }
    },
    [notifyTerminalOnce, startPolling, stopPolling],
  );

  const startRun = useCallback(
    async (payload: ResearchRunStartPayload) => {
      if (startingRef.current || runStatusRef.current?.status === "running") return;
      startingRef.current = true;
      setStartingRun(true);
      setPollError(false);
      stopPolling();
      try {
        const initial = await startResearchRun(payload);
        if (!mountedRef.current) return;
        setRunStatus(initial);
        if (!isResearchRunTerminal(initial.status)) {
          startPolling(initial.run_id);
        } else {
          notifyTerminalOnce(initial);
        }
      } catch (error) {
        if (!mountedRef.current) return;
        const conflictRunId = researchRunConflictRunId(error);
        if (conflictRunId) {
          try {
            const active = (await pollResearchRun(conflictRunId).catch(() => getActiveResearchRun())) ?? null;
            if (!mountedRef.current) return;
            if (active) {
              adoptRun(active, true);
              return;
            }
          } catch (adoptError) {
            if (mountedRef.current) optionsRef.current.onStartError(adoptError);
            return;
          }
        }
        optionsRef.current.onStartError(error);
      } finally {
        startingRef.current = false;
        if (mountedRef.current) setStartingRun(false);
      }
    },
    [adoptRun, mountedRef, notifyTerminalOnce, startPolling, stopPolling],
  );

  const cancelRun = useCallback(async () => {
    const current = runStatusRef.current;
    if (!current || current.status !== "running") return;
    setCancellingRun(true);
    try {
      const next = await cancelResearchRun(current.run_id);
      if (!mountedRef.current) return;
      setRunStatus(next);
      if (isResearchRunTerminal(next.status)) {
        stopPolling();
        setPollError(false);
        handledTerminalIdRef.current = next.run_id;
      }
    } catch (error) {
      if (!mountedRef.current) return;
      if (error instanceof GatewayRequestError && error.status === 404) {
        stopPolling();
        setRunStatus(null);
        setPollError(false);
        optionsRef.current.onLost();
        return;
      }
      optionsRef.current.onCancelError(error);
    } finally {
      if (mountedRef.current) setCancellingRun(false);
    }
  }, [mountedRef, stopPolling]);

  return {
    runStatus,
    startingRun,
    cancellingRun,
    pollError,
    startRun,
    cancelRun,
  };
}
