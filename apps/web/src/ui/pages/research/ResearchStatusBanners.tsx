import type { ResearchRunStatusResponse, ResearchSyncJob } from "@/generated/gateway-response-contracts";
import { isResearchSyncJobTerminal } from "@/ui/domains/research/research-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

interface ResearchStatusBannersProps {
  isRunning: boolean;
  runStatus: ResearchRunStatusResponse | null;
  runPollError: boolean;
  cancellingRun: boolean;
  onCancelRun: () => void;
  scanningBreadth: boolean;
  fillingDaily: boolean;
  syncJob: ResearchSyncJob | null;
  syncPollError: boolean;
  syncCancelling: boolean;
  onCancelSyncJob: () => void;
}

/** 研究页顶栏双后台任务（战略研报 + 广度/日线同步）实时进度条，脱离折叠支柱独立常驻呈现。 */
export function ResearchStatusBanners({
  isRunning,
  runStatus,
  runPollError,
  cancellingRun,
  onCancelRun,
  scanningBreadth,
  fillingDaily,
  syncJob,
  syncPollError,
  syncCancelling,
  onCancelSyncJob,
}: ResearchStatusBannersProps) {
  const t = useT();
  const activeRun = runStatus?.status === "running" ? runStatus : null;
  const activeSyncJob =
    syncJob &&
    !isResearchSyncJobTerminal(syncJob.status) &&
    (syncJob.kind === "breadth" || syncJob.kind === "daily_history")
      ? syncJob
      : null;
  const showTopSyncBanner = scanningBreadth || fillingDaily;
  const topSyncDetail = activeSyncJob?.detail ?? (scanningBreadth ? t("正在扫描全市场广度…") : t("正在补齐日线历史…"));
  const topSyncProgress =
    activeSyncJob && activeSyncJob.progress.total > 0
      ? ` (${activeSyncJob.progress.done}/${activeSyncJob.progress.total})`
      : "";

  return (
    <>
      {isRunning ? (
        <div className="research-run-banner" role="status">
          <span className="shimmer-text">
            {activeRun
              ? t("正在生成研究备忘录：{detail}", { detail: activeRun.detail ?? activeRun.stage })
              : t("正在提交战略研究任务…")}
            {runPollError ? ` · ${t("进度获取失败，正在重试")}` : ""}
          </span>
          {activeRun ? (
            <Button size="dense" variant="quiet" disabled={cancellingRun} onClick={onCancelRun}>
              {cancellingRun ? t("正在取消…") : t("取消研究")}
            </Button>
          ) : null}
        </div>
      ) : null}

      {showTopSyncBanner ? (
        <div className="research-run-banner" role="status">
          <span className="shimmer-text">
            {`${topSyncDetail}${topSyncProgress}`}
            {syncPollError ? ` · ${t("进度获取失败，正在重试")}` : ""}
          </span>
          {activeSyncJob ? (
            <Button size="dense" variant="quiet" disabled={syncCancelling} onClick={onCancelSyncJob}>
              {syncCancelling ? t("正在取消…") : t("取消同步")}
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
