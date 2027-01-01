import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { useT, tWarn } from "@/ui/lib/i18n/ui-language";
import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import { Button } from "@/ui/primitives/button/Button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { SegmentedControl } from "@/ui/primitives/segmented-control/SegmentedControl";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import {
  MARKET_DATA_BARS_MAX,
  MARKET_DATA_BARS_MIN,
  isMarketDownloadFinished,
  type MarketDownloadEntryResponse,
  type MarketDownloadJobStatus,
} from "@/ui/domains/settings/market-data-client";
import type { MarketDataRuntime } from "@/ui/domains/settings/market-data-runtime-contract";
import { useMarketDataRuntime } from "@/ui/domains/settings/use-market-data-runtime";
import { CoverageCard } from "./MarketDataCoverageCard";
import { MarketDataStorageSection } from "./MarketDataStorageSection";
import { MarketDownloadProgressSection } from "./MarketDownloadProgressSection";
import { formatCount } from "./settings-page-utils";
import {
  resolveMarketDataDownloadSelection,
  type DepthSelection,
  type MarketDownloadTimeframeTier,
} from "./market-data-download-selection";
import { useMarketStorage } from "./use-market-storage";

const DEPTH_OPTIONS: Array<{ label: string; value: DepthSelection }> = [
  { label: "1 年", value: "1y" },
  { label: "3 年", value: "3y" },
  { label: "全部", value: "all" },
  { label: "自定义根数", value: "custom" },
];

const JOB_STATUS_COPY: Record<MarketDownloadJobStatus, { label: string; tone: string }> = {
  pending: { label: "等待中", tone: "neutral" },
  running: { label: "下载中", tone: "neutral" },
  done: { label: "已完成", tone: "connected" },
  failed: { label: "失败", tone: "error" },
  cancelled: { label: "已取消", tone: "neutral" },
};

function depthHint(selection: DepthSelection | null, customBars: string, customBarsValid: boolean): string {
  if (selection === null) return tWarn("请选择下载深度。");
  if (selection === "custom") {
    return customBarsValid
      ? tWarn("按每个周期各自往回取 {count} 根。", { count: formatCount(Number(customBars.trim())) })
      : tWarn("请输入 {min}–{max} 之间的整数根数。", {
          min: MARKET_DATA_BARS_MIN,
          max: formatCount(MARKET_DATA_BARS_MAX),
        });
  }
  if (selection === "1y") return tWarn("从最后一根已关盘 K 线往回取 1 年。");
  if (selection === "3y") return tWarn("从最后一根已关盘 K 线往回取 3 年。");
  return tWarn("从最后一根已关盘 K 线往回取到上游最早。");
}

interface MarketDataModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  focusSymbol?: string | null;
  initialScope?: MarketDownloadScope;
  runtime?: MarketDataRuntime;
}

export function MarketDataModal(props: MarketDataModalProps) {
  if (props.runtime) {
    return <MarketDataModalBody {...props} runtime={props.runtime} />;
  }
  return <MarketDataModalStandalone {...props} />;
}

function MarketDataModalStandalone(props: Omit<MarketDataModalProps, "runtime">) {
  const runtime = useMarketDataRuntime({ enabled: false, emitNotifications: false });
  return <MarketDataModalBody {...props} runtime={runtime} />;
}

function MarketDataModalBody({
  open,
  onOpenChange,
  focusSymbol = null,
  initialScope = "all",
  runtime,
}: Omit<MarketDataModalProps, "runtime"> & { runtime: MarketDataRuntime }) {
  const [scope, setScope] = useState<MarketDownloadScope>(initialScope === "focus" && focusSymbol ? "focus" : "all");
  const [timeframeTier, setTimeframeTier] = useState<MarketDownloadTimeframeTier>("core");
  const [depthSelection, setDepthSelection] = useState<DepthSelection | null>(null);
  const [customBars, setCustomBars] = useState("");
  const openedRef = useRef(false);

  const {
    coverage,
    coverageLoading,
    coverageError,
    activeJob: job,
    activeJobUnknown,
    starting,
    cancelling,
    cancelRequested,
    adoptedJobId,
    actionError,
    syncError,
    syncing,
    earliestProbe,
    refreshCoverage,
    askActiveJob,
    startDownload,
    cancelDownload,
    syncNow,
    clearAdopted,
    startEarliestProbe,
    cancelEarliestProbe,
    notifyStorageMutated,
  } = runtime;

  useEffect(() => {
    if (open) return;
    setDepthSelection(null);
    setCustomBars("");
    clearAdopted();
  }, [clearAdopted, open]);

  useEffect(() => {
    if (!open) {
      openedRef.current = false;
      return;
    }
    if (openedRef.current) return;
    openedRef.current = true;
    setScope(initialScope === "focus" && focusSymbol ? "focus" : "all");
    setTimeframeTier("core");
    askActiveJob();
    void refreshCoverage();
  }, [askActiveJob, focusSymbol, initialScope, open, refreshCoverage]);

  const selection = useMemo(
    () =>
      resolveMarketDataDownloadSelection({
        coverage,
        focusSymbol,
        scope,
        timeframeTier,
        depthSelection,
        customBars,
        job,
        starting,
        cancelling,
        adoptedJobId,
      }),
    [adoptedJobId, cancelling, coverage, customBars, depthSelection, focusSymbol, job, scope, starting, timeframeTier],
  );

  const handleStart = useCallback(async () => {
    if (!selection.depth || selection.symbols.length === 0 || selection.timeframes.length === 0) return;
    await startDownload({
      symbols: selection.symbols,
      timeframes: selection.timeframes,
      depth: selection.depth,
    });
  }, [selection.depth, selection.symbols, selection.timeframes, startDownload]);

  const storage = useMarketStorage({ open, onDeleted: () => void notifyStorageMutated() });
  const entries = job?.entries ?? [];
  const finished = job !== null && isMarketDownloadFinished(job.status);
  const runningEntry = entries.find((entry) => entry.status === "running") ?? null;
  const failedEntries = entries.filter(
    (entry): entry is MarketDownloadEntryResponse & { error: string } => entry.error !== null,
  );
  const statusCopy = job ? JOB_STATUS_COPY[job.status] : null;
  const t = useT();

  return (
    <Modal
      closeDisabled={storage.confirmingSymbol !== null || storage.deletingSymbol !== null}
      description={t("检查自选交易对在本机的覆盖与占用，并按交易对补下历史。")}
      dismissible={storage.confirmingSymbol === null && storage.deletingSymbol === null}
      footer={
        <Button
          disabled={storage.confirmingSymbol !== null || storage.deletingSymbol !== null}
          size="compact"
          variant="quiet"
          onClick={() => onOpenChange(false)}
        >
          {t("关闭")}
        </Button>
      }
      onOpenChange={onOpenChange}
      open={open}
      title={t("行情数据")}
      width="narrow"
    >
      <MarketDataStorageSection
        confirmingSymbol={storage.confirmingSymbol}
        deleteError={storage.deleteError}
        deletingSymbol={storage.deletingSymbol}
        error={storage.error}
        loading={storage.loading}
        onAskDelete={storage.askDelete}
        onCancelDelete={storage.cancelDelete}
        onConfirmDelete={() => void storage.confirmDelete()}
        onReload={() => void storage.load()}
        report={storage.report}
      />

      <section className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="m-0 type-title-sm text-text-primary">{t("本地覆盖")}</h3>
          <Button disabled={coverageLoading} onClick={() => void refreshCoverage()} size="compact" variant="quiet">
            {coverageLoading ? t("检查中…") : t("检查")}
          </Button>
        </div>
        {coverageError ? (
          <div className="settings-inspector-empty" role="alert">
            <strong>
              {coverage === null ? t("覆盖情况读取失败") : t("覆盖情况读取失败（下方是上一次读到的结果）")}
            </strong>
            <span>{formatErrorFact(coverageError)}</span>
          </div>
        ) : null}
        {coverage === null && !coverageError ? <CoveragePending /> : null}
        {coverage?.length === 0 ? (
          <div className="settings-inspector-empty">
            <strong>{t("自选中还没有交易对")}</strong>
            <span>{t("先在侧栏把交易对加入自选，这里才会列出可检查的行情数据。")}</span>
          </div>
        ) : null}
        {(coverage ?? []).length > 0 ? (
          <div className="settings-inspector-panel">
            {(coverage ?? []).map((item) => (
              <CoverageCard
                batch={earliestProbe}
                item={item}
                key={item.symbol}
                onCancelProbe={cancelEarliestProbe}
                onProbe={(symbol, timeframes) => void startEarliestProbe(symbol, timeframes)}
              />
            ))}
          </div>
        ) : null}
      </section>

      <section className="grid gap-2">
        {selection.canScopeFocus && focusSymbol ? (
          <div className="grid gap-1.5">
            <span className="type-label-sm text-text-secondary">{t("下载范围")}</span>
            <SegmentedControl
              ariaLabel={t("下载范围")}
              onValueChange={(value) => setScope(value as MarketDownloadScope)}
              options={[
                { label: t("全部自选"), value: "all" },
                { label: t("仅 {symbol}", { symbol: focusSymbol }), value: "focus" },
              ]}
              size="compact"
              value={selection.effectiveScope}
            />
          </div>
        ) : null}
        {selection.hasExtendedTimeframes ? (
          <div className="grid gap-1.5">
            <span className="type-label-sm text-text-secondary">{t("周期档位")}</span>
            <SegmentedControl
              ariaLabel={t("周期档位")}
              onValueChange={(value) => setTimeframeTier(value as MarketDownloadTimeframeTier)}
              options={[
                { label: t("常用大周期"), value: "core" },
                { label: t("全部周期"), value: "all" },
              ]}
              size="compact"
              value={selection.effectiveTimeframeTier}
            />
            <p className="m-0 type-body-xs text-text-secondary">
              {selection.effectiveTimeframeTier === "core"
                ? t("1h / 4h / 1d / 1w，覆盖研究态势舱与主力分析，下载更快。")
                : t("含 15m / 30m 等全部 {count} 个周期，适合短线细周期复盘。", {
                    count: selection.allTimeframes.length,
                  })}
            </p>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="m-0 type-title-sm text-text-primary">{t("下载深度")}</h3>
          <Button aria-busy={starting} disabled={!selection.canStart} onClick={() => void handleStart()} size="compact">
            {starting ? t("启动中…") : t("开始下载")}
          </Button>
        </div>
        <SegmentedControl
          ariaLabel={t("下载深度")}
          onValueChange={(value) => setDepthSelection(value as DepthSelection)}
          options={DEPTH_OPTIONS.map((option) => ({ ...option, label: t(option.label) }))}
          size="default"
          value={depthSelection ?? ""}
        />
        {depthSelection === "custom" ? (
          <TextInput
            className="settings-input"
            label={t("根数")}
            max={MARKET_DATA_BARS_MAX}
            min={MARKET_DATA_BARS_MIN}
            onChange={(event) => setCustomBars(event.target.value)}
            step={1}
            type="number"
            value={customBars}
          />
        ) : null}
        <p className="m-0 type-body-xs text-text-secondary">
          {depthHint(depthSelection, customBars, selection.customBarsValid)}
        </p>
        <p className="m-0 type-body-xs text-text-secondary">
          {selection.symbols.length > 0
            ? selection.effectiveScope === "focus" && focusSymbol
              ? t("将仅对 {symbol} × {timeframes} 个周期（共 {total} 段）下载所选深度。", {
                  symbol: focusSymbol,
                  timeframes: selection.timeframes.length,
                  total: selection.timeframes.length,
                })
              : t("将对上列 {symbols} 个交易对 × {timeframes} 个周期（共 {total} 段）下载所选深度。", {
                  symbols: selection.symbols.length,
                  timeframes: selection.timeframes.length,
                  total: selection.symbols.length * selection.timeframes.length,
                })
            : t("覆盖情况出来后才知道要下载哪些交易对。")}
        </p>
        {actionError ? (
          <p className="settings-feedback settings-feedback--error" role="alert">
            {formatErrorFact(actionError)}
          </p>
        ) : null}
      </section>

      {activeJobUnknown && !selection.jobRunning ? (
        <p className="m-0 type-body-xs text-text-secondary" role="status">
          {t("这次没读到「有没有下载在跑」——如果确实有一个在跑，它仍在跑。")}
        </p>
      ) : null}

      {job && statusCopy ? (
        <MarketDownloadProgressSection
          job={job}
          statusCopy={statusCopy}
          entries={entries}
          finished={finished}
          runningEntry={runningEntry}
          failedEntries={failedEntries}
          adoptedRunningJob={selection.adoptedRunningJob}
          cancelRequested={cancelRequested}
          cancelling={cancelling}
          onCancel={() => void cancelDownload()}
          syncError={syncError}
          syncing={syncing}
          onSyncNow={() => void syncNow()}
        />
      ) : null}
    </Modal>
  );
}

function CoveragePending() {
  const t = useT();
  return (
    <div className="settings-inspector-empty">
      <strong>{t("正在确认行情数据覆盖情况")}</strong>
      <span>{t("正在读取本机行情库里各交易对的库文件占用与逐周期覆盖。")}</span>
    </div>
  );
}
