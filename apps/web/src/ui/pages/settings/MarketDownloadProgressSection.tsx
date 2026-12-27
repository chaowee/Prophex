import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { currentUiLanguage, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatMarketDiagnosticDetail } from "@/ui/lib/market-diagnostics";
import { Button } from "@/ui/primitives/button/Button";
import { formatTimestampOrDash as formatTimestamp, formatTimeframeLabel } from "@/ui/lib/presentation";

import { InspectorRow } from "./InspectorRow";
import type { MarketDownloadEntryResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";
import { formatCount } from "./settings-page-utils";

interface MarketDownloadProgressSectionProps {
  job: MarketDownloadJobResponse;
  statusCopy: { label: string; tone: string };
  entries: MarketDownloadEntryResponse[];
  finished: boolean;
  runningEntry: MarketDownloadEntryResponse | null;
  failedEntries: Array<MarketDownloadEntryResponse & { error: string }>;
  adoptedRunningJob: boolean;
  cancelRequested: boolean;
  cancelling: boolean;
  onCancel: () => void;
  syncError: ErrorFact | null;
  syncing: boolean;
  onSyncNow: () => void;
}

function entryKey(entry: MarketDownloadEntryResponse): string {
  return `${entry.symbol}-${entry.timeframe}`;
}

function sumBy(entries: MarketDownloadEntryResponse[], field: "fetched_bars" | "missing_bars"): number {
  return entries.reduce((total, entry) => total + entry[field], 0);
}

/** 下载进度那一节：任务账、取消、同步失败与上游原话的失败段。 */
export function MarketDownloadProgressSection({
  job,
  statusCopy,
  entries,
  finished,
  runningEntry,
  failedEntries,
  adoptedRunningJob,
  cancelRequested,
  cancelling,
  onCancel,
  syncError,
  syncing,
  onSyncNow,
}: MarketDownloadProgressSectionProps) {
  const t = useT();
  const language = useUiLanguage();
  const formattedFailedEntries = failedEntries.map((entry) => {
    const formatted = formatMarketDiagnosticDetail(entry.error, language) ?? entry.error;
    return {
      entry,
      displayError: formatted,
      isVerbatim: formatted === entry.error,
    };
  });
  const allVerbatim = formattedFailedEntries.every((item) => item.isVerbatim);
  const warmingDerivatives =
    !finished &&
    !runningEntry &&
    entries.length > 0 &&
    entries.every((entry) => entry.status !== "pending" && entry.status !== "running");
  return (
    <section className="grid gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="m-0 type-title-sm text-text-primary">{t("下载进度")}</h3>
        <span className={`status-pill status-pill--${statusCopy.tone}`}>{t(statusCopy.label)}</span>
      </div>
      {adoptedRunningJob ? (
        <p className="m-0 type-body-xs text-text-secondary" role="status">
          {t("已有一个下载在跑：本次没有开始新的下载，下面显示的是那个任务的进度。")}
        </p>
      ) : null}
      <div className="settings-inspector-panel">
        <InspectorRow
          label={t("任务")}
          value={t("{job} · 开始于 {time}", { job: job.job_id, time: formatTimestamp(job.created_at) })}
        />
        <InspectorRow
          label={t("完成段数")}
          value={`${entries.filter((entry) => entry.status === "done").length} / ${entries.length}`}
        />
        <InspectorRow
          label={t("本次取到")}
          value={t("{count} 根", { count: formatCount(sumBy(entries, "fetched_bars")) })}
        />
        <InspectorRow
          label={t("账上仍缺")}
          value={t("{count} 根", { count: formatCount(sumBy(entries, "missing_bars")) })}
        />
        {runningEntry && !finished ? (
          <InspectorRow
            label={t("当前段")}
            value={`${runningEntry.symbol} · ${formatTimeframeLabel(runningEntry.timeframe, currentUiLanguage())}`}
          />
        ) : warmingDerivatives ? (
          <InspectorRow label={t("当前段")} value={t("正在采集衍生品数据")} />
        ) : null}
      </div>
      {finished ? (
        <p className="m-0 type-body-xs text-text-secondary">{t("任务已结束。重新下载会从缺口继续。")}</p>
      ) : cancelRequested ? (
        <p className="m-0 type-body-xs text-text-secondary">
          {t("取消已请求：正在取的那一批数据会取完，之后状态才会变成已取消。")}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center justify-end gap-3">
        <Button disabled={finished || cancelling} onClick={onCancel} size="compact" variant="quiet">
          {cancelling ? t("取消中…") : t("取消下载")}
        </Button>
      </div>
      {syncError ? (
        <div className="settings-inspector-empty" role="alert">
          <strong>{t("进度同步失败")}</strong>
          <span>{formatErrorFact(syncError)}</span>
          <Button disabled={syncing} onClick={onSyncNow} size="compact" variant="ghost">
            {syncing ? t("同步中…") : t("重新同步")}
          </Button>
        </div>
      ) : null}
      {formattedFailedEntries.length > 0 ? (
        <div className="grid gap-2">
          <h4 className="m-0 type-label-sm text-text-tertiary">
            {allVerbatim ? t("失败段（以下是上游原话）") : t("失败段原因")}
          </h4>
          <div className="settings-inspector-panel">
            {formattedFailedEntries.map(({ entry, displayError }) => (
              <InspectorRow
                key={entryKey(entry)}
                label={`${entry.symbol} · ${formatTimeframeLabel(entry.timeframe, currentUiLanguage())}`}
                value={displayError}
              />
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}
