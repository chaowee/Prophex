import { useCallback, useRef, useState } from "react";

import type { AnalogPresetId, OutputLanguage, ResearchLensId } from "@/generated/gateway-contracts";
import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { tWarn } from "@/ui/lib/i18n/ui-language";
import { useBackoffJobPoller } from "@/ui/lib/use-polling";

import { cancelResearchRun, pollResearchRun, startResearchRun } from "@/ui/domains/research/research-client";
import type { ResearchRunStatusResponse } from "@/generated/gateway-response-contracts";

const RUN_POLL_BACKOFF_MS = [1_200, 3_000, 5_000] as const;

interface UseResearchRunPollingOptions {
  onCompleted: (researchId: string) => void | Promise<void>;
  onErrorMessage: (message: string) => void;
  onStartError: (error: unknown) => void;
  onCancelError: (error: unknown) => void;
  onLost: () => void;
}

export function useResearchRunPolling(options: UseResearchRunPollingOptions) {
  const [runStatus, setRunStatus] = useState<ResearchRunStatusResponse | null>(null);
  const [startingRun, setStartingRun] = useState(false);
  const [cancellingRun, setCancellingRun] = useState(false);
  const [pollError, setPollError] = useState(false);

  const startingRef = useRef(false);
  const runStatusRef = useRef<ResearchRunStatusResponse | null>(null);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  runStatusRef.current = runStatus;

  const { mountedRef, startPolling, stopPolling } = useBackoffJobPoller<ResearchRunStatusResponse>({
    backoffMs: RUN_POLL_BACKOFF_MS,
    fetchJob: (runId, signal) => pollResearchRun(runId, signal),
    isTerminal: (next) => next.status === "completed" || next.status === "failed" || next.status === "cancelled",
    onUpdate: setRunStatus,
    onTerminal: async (next) => {
      if (next.status === "completed") {
        if (next.research_id) {
          await optionsRef.current.onCompleted(next.research_id);
        } else {
          optionsRef.current.onErrorMessage(next.error ?? tWarn("研报生成已完成，但未返回研报编号。"));
        }
        return;
      }
      if (next.error) optionsRef.current.onErrorMessage(next.error);
    },
    onNotFound: () => {
      setRunStatus(null);
      optionsRef.current.onLost();
    },
    onPollErrorChange: setPollError,
  });

  const startRun = useCallback(
    async (payload: {
      lens: ResearchLensId;
      symbol?: string | null;
      question?: string | null;
      analog_preset: AnalogPresetId;
      lookback_days: number;
      web_enabled: boolean;
      output_language: OutputLanguage;
    }) => {
      if (startingRef.current || runStatusRef.current?.status === "running") return;
      startingRef.current = true;
      setStartingRun(true);
      setPollError(false);
      stopPolling();
      try {
        const initial = await startResearchRun(payload);
        if (!mountedRef.current) return;
        setRunStatus(initial);
        if (initial.status === "running") {
          startPolling(initial.run_id);
        } else if (initial.status === "completed" && initial.research_id) {
          await optionsRef.current.onCompleted(initial.research_id);
        } else if (initial.error) {
          optionsRef.current.onErrorMessage(initial.error);
        }
      } catch (error) {
        if (mountedRef.current) {
          optionsRef.current.onStartError(error);
        }
      } finally {
        startingRef.current = false;
        if (mountedRef.current) setStartingRun(false);
      }
    },
    [mountedRef, startPolling, stopPolling],
  );

  const cancelRun = useCallback(async () => {
    const current = runStatusRef.current;
    if (!current || current.status !== "running") return;
    setCancellingRun(true);
    try {
      const next = await cancelResearchRun(current.run_id);
      if (!mountedRef.current) return;
      setRunStatus(next);
      if (next.status !== "running") {
        stopPolling();
        setPollError(false);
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
