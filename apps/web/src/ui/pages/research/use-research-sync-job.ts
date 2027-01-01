import { useCallback, useEffect, useRef, useState } from "react";

import type { ResearchSyncJobKind } from "@/generated/gateway-contracts";
import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { useBackoffJobPoller } from "@/ui/lib/use-polling";

import {
  cancelResearchSyncJob,
  getActiveResearchSyncJob,
  getResearchSyncJob,
  isResearchSyncJobTerminal,
  researchSyncConflictJobId,
  startResearchSyncJob,
} from "@/ui/domains/research/research-client";
import type { ResearchSyncJob } from "@/generated/gateway-response-contracts";

const SYNC_POLL_BACKOFF_MS = [1_000, 2_000, 4_000] as const;

interface UseResearchSyncJobOptions {
  enabled?: boolean;
  onTerminal?: (job: ResearchSyncJob) => void | Promise<void>;
  onAdopted?: (job: ResearchSyncJob) => void;
  onLost?: (jobId: string) => void;
  onStartError?: (error: unknown, kind: ResearchSyncJobKind) => void;
  onCancelError?: (error: unknown) => void;
}

export function useResearchSyncJob(options: UseResearchSyncJobOptions = {}) {
  const enabled = options.enabled ?? true;
  const [job, setJob] = useState<ResearchSyncJob | null>(null);
  const [starting, setStarting] = useState(false);
  const [startingKind, setStartingKind] = useState<ResearchSyncJobKind | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [pollError, setPollError] = useState(false);

  const handledTerminalIdRef = useRef<string | null>(null);
  const startingRef = useRef(false);
  const jobRef = useRef<ResearchSyncJob | null>(null);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  jobRef.current = job;

  const notifyTerminalOnce = useCallback((terminalJob: ResearchSyncJob) => {
    if (handledTerminalIdRef.current === terminalJob.job_id) return;
    handledTerminalIdRef.current = terminalJob.job_id;
    void optionsRef.current.onTerminal?.(terminalJob);
  }, []);

  const { mountedRef, startPolling, stopPolling } = useBackoffJobPoller<ResearchSyncJob>({
    backoffMs: SYNC_POLL_BACKOFF_MS,
    fetchJob: (jobId, signal) => getResearchSyncJob(jobId, { signal }),
    isTerminal: (next) => isResearchSyncJobTerminal(next.status),
    onUpdate: setJob,
    onTerminal: notifyTerminalOnce,
    onNotFound: (jobId) => {
      setJob(null);
      optionsRef.current.onLost?.(jobId);
    },
    onPollErrorChange: setPollError,
  });

  // 挂载或网关恢复连接时自动探测并接管运行中的研究同步任务；卸载只清定时器，绝不取消后台任务。
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    void getActiveResearchSyncJob({ signal: controller.signal })
      .then((active) => {
        if (!mountedRef.current || controller.signal.aborted || !active) return;
        setJob(active);
        setPollError(false);
        if (!isResearchSyncJobTerminal(active.status)) {
          startPolling(active.job_id);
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

  const startJob = useCallback(
    async (payload: { kind: ResearchSyncJobKind; symbol?: string | null; force?: boolean }) => {
      if (startingRef.current) return null;
      startingRef.current = true;
      setStarting(true);
      setStartingKind(payload.kind);
      setPollError(false);
      try {
        const started = await startResearchSyncJob(payload);
        if (!mountedRef.current) return started;
        setJob(started);
        if (isResearchSyncJobTerminal(started.status)) {
          stopPolling();
          notifyTerminalOnce(started);
        } else {
          startPolling(started.job_id);
        }
        return started;
      } catch (error) {
        if (!mountedRef.current) return null;
        const conflictJobId = researchSyncConflictJobId(error);
        if (conflictJobId) {
          try {
            const active = (await getResearchSyncJob(conflictJobId).catch(() => getActiveResearchSyncJob())) ?? null;
            if (!mountedRef.current) return active;
            if (active) {
              setJob(active);
              optionsRef.current.onAdopted?.(active);
              if (isResearchSyncJobTerminal(active.status)) {
                stopPolling();
                notifyTerminalOnce(active);
              } else {
                startPolling(active.job_id);
              }
              return active;
            }
          } catch (adoptError) {
            if (mountedRef.current) {
              optionsRef.current.onStartError?.(adoptError, payload.kind);
            }
            return null;
          }
        }
        optionsRef.current.onStartError?.(error, payload.kind);
        return null;
      } finally {
        startingRef.current = false;
        if (mountedRef.current) {
          setStarting(false);
          setStartingKind(null);
        }
      }
    },
    [mountedRef, notifyTerminalOnce, startPolling, stopPolling],
  );

  const cancelJob = useCallback(async () => {
    const current = jobRef.current;
    if (!current || isResearchSyncJobTerminal(current.status)) return;
    setCancelling(true);
    try {
      const next = await cancelResearchSyncJob(current.job_id);
      if (!mountedRef.current) return;
      setJob(next);
      if (isResearchSyncJobTerminal(next.status)) {
        stopPolling();
        notifyTerminalOnce(next);
      }
    } catch (error) {
      if (!mountedRef.current) return;
      if (error instanceof GatewayRequestError && error.status === 404) {
        stopPolling();
        setJob(null);
        setPollError(false);
        optionsRef.current.onLost?.(current.job_id);
        return;
      }
      optionsRef.current.onCancelError?.(error);
    } finally {
      if (mountedRef.current) setCancelling(false);
    }
  }, [mountedRef, notifyTerminalOnce, stopPolling]);

  const isActive = job !== null && !isResearchSyncJobTerminal(job.status);

  return {
    job,
    isActive,
    starting,
    startingKind,
    cancelling,
    pollError,
    startJob,
    cancelJob,
  };
}
