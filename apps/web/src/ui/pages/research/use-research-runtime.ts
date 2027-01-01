import { useCallback, useMemo, useState } from "react";

import type { ResearchSyncJobKind } from "@/generated/gateway-contracts";
import type { GlobalResearchRuntime } from "@/ui/domains/research/research-runtime-contract";
import { gatewayErrorFact, keyFact, type MessageFact } from "@/ui/lib/gateway-client";
import { zhKey } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { describeResearchSyncOutcome } from "./research-cockpit-model";
import { useResearchRunPolling } from "./use-research-run-polling";
import { useResearchSyncJob } from "./use-research-sync-job";

function syncSubjectForKind(kind: ResearchSyncJobKind): string {
  return kind === "macro"
    ? zhKey("同步宏观数据")
    : kind === "breadth"
      ? zhKey("扫描全市场广度")
      : zhKey("补齐日线历史");
}

/**
 * 全站唯一战略研究运行时：同时服务壳层常驻与独立页面单测，消除 `useResearchSyncRun` 内的双路径分叉。
 */
export function useResearchRuntime({ enabled }: { enabled: boolean }): GlobalResearchRuntime {
  const notify = useOptionalNotify();
  const [cockpitVersion, setCockpitVersion] = useState(0);
  const [documentsVersion, setDocumentsVersion] = useState(0);
  const [completedResearchId, setCompletedResearchId] = useState<string | null>(null);

  const emitFeedback = useCallback(
    (tone: "info" | "success" | "warning" | "error", message: MessageFact, key: string) => {
      if (!notify) return;
      if (tone === "error" || tone === "warning") {
        notify.error(message, { key, scope: "research" });
      } else {
        notify.success(message, { key, scope: "research" });
      }
    },
    [notify],
  );

  const sync = useResearchSyncJob({
    enabled,
    onTerminal: (finished) => {
      setCockpitVersion((v) => v + 1);
      const feedback = describeResearchSyncOutcome(finished);
      if (feedback) emitFeedback(feedback.tone, feedback.fact, feedback.key);
    },
    onAdopted: () => {
      emitFeedback("info", keyFact("已有同步任务正在运行，已接管当前进度。"), "research-sync");
    },
    onLost: () => {
      setCockpitVersion((v) => v + 1);
      emitFeedback("warning", keyFact("同步任务已中断（网关可能已重启），请重新发起。"), "research-sync");
    },
    onStartError: (err, kind) => {
      emitFeedback("error", gatewayErrorFact(err, syncSubjectForKind(kind)), "research-sync");
    },
    onCancelError: (err) => {
      emitFeedback("error", gatewayErrorFact(err, "取消同步任务"), "research-sync");
    },
  });

  const run = useResearchRunPolling({
    enabled,
    onCompleted: (researchId) => {
      setDocumentsVersion((v) => v + 1);
      setCockpitVersion((v) => v + 1);
      setCompletedResearchId(researchId);
      emitFeedback("success", keyFact("战略研究备忘录已生成。"), "research-run");
    },
    onAdopted: () => {
      emitFeedback("info", keyFact("已有战略研究任务正在运行，已接管当前进度。"), "research-run");
    },
    onErrorMessage: (message) => {
      emitFeedback("error", message, "research-run");
    },
    onStartError: (err) => {
      emitFeedback("error", gatewayErrorFact(err, "启动研究"), "research-run");
    },
    onCancelError: (err) => {
      emitFeedback("error", gatewayErrorFact(err, "取消研究"), "research-run");
    },
    onLost: () => {
      emitFeedback("warning", keyFact("研报任务已丢失（网关可能已重启），请重新发起。"), "research-run");
    },
  });

  const consumeCompletedResearchId = useCallback((researchId: string) => {
    setCompletedResearchId((current) => (current === researchId ? null : current));
  }, []);

  const isBusy = run.startingRun || run.runStatus?.status === "running" || sync.starting || sync.isActive;

  return useMemo(
    () => ({
      syncJob: sync.job,
      syncActive: sync.isActive,
      syncStartingKind: sync.startingKind,
      syncCancelling: sync.cancelling,
      syncPollError: sync.pollError,
      runStatus: run.runStatus,
      startingRun: run.startingRun,
      cancellingRun: run.cancellingRun,
      runPollError: run.pollError,
      isBusy,
      cockpitVersion,
      documentsVersion,
      completedResearchId,
      consumeCompletedResearchId,
      startSyncJob: sync.startJob,
      cancelSyncJob: sync.cancelJob,
      startRun: run.startRun,
      cancelRun: run.cancelRun,
    }),
    [
      cockpitVersion,
      completedResearchId,
      consumeCompletedResearchId,
      documentsVersion,
      isBusy,
      run.cancelRun,
      run.cancellingRun,
      run.pollError,
      run.runStatus,
      run.startRun,
      run.startingRun,
      sync.cancelJob,
      sync.cancelling,
      sync.isActive,
      sync.job,
      sync.pollError,
      sync.startJob,
      sync.startingKind,
    ],
  );
}
