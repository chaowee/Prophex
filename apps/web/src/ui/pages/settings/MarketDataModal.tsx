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
  type MarketDataCoverageResponse,
  type MarketDownloadEntryResponse,
  type MarketDownloadJobResponse,
  type MarketDownloadJobStatus,
} from "@/ui/domains/settings/market-data-client";
import { CoverageCard } from "./MarketDataCoverageCard";
import { MarketDataStorageSection } from "./MarketDataStorageSection";
import { MarketDownloadProgressSection } from "./MarketDownloadProgressSection";
import { formatCount } from "./settings-page-utils";
import { type DepthSelection, type MarketDownloadTimeframeTier } from "./market-data-download-selection";
import { useMarketDataDownload } from "./use-market-data-download";
import { useMarketDataEarliestProbe } from "./use-market-data-earliest-probe";
import { useMarketStorage } from "./use-market-storage";

/**
 * 「行情数据」浮层：自选逐条的覆盖/缺口/占用 → 选深度 → 下载 → 看进度（可取消）。
 *
 * 三态纪律与覆盖读数的措辞在 `MarketDataCoverageCard`（那一块连同它的形如"每一句话都要能被
 * 后端数据兑现"的规则一起拆在那里）；本文件只管三件事：读覆盖、选深度、看/取消下载。
 *
 * 本层另有一条规矩：段的 `error` 是**上游原话**，逐字照抄，不翻译也不归纳成一句通用文案。
 */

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

/**
 * 重探结果那一行与覆盖卡统一由 `MarketDataCoverageCard` 呈现，本文件只负责弹窗流程。
 */

interface MarketDataModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  focusSymbol?: string | null;
  initialScope?: MarketDownloadScope;
  onJobChange?: (job: MarketDownloadJobResponse | null) => void;
  onCoverageChange?: (coverage: MarketDataCoverageResponse[] | null) => void;
}

export function MarketDataModal({
  open,
  onOpenChange,
  focusSymbol = null,
  initialScope = "all",
  onJobChange,
  onCoverageChange,
}: MarketDataModalProps) {
  const state = useMarketDataDownload({ open, focusSymbol, initialScope, onJobChange, onCoverageChange });
  // 重探会改上游起点那一列，所以每次跑完都重读一遍覆盖：屏幕上不许留着旧的那一套读数。
  const probe = useMarketDataEarliestProbe({ open, onFinished: () => void state.check() });
  // 清理一个库之后覆盖读数也要跟着重读：两块读数描述的是同一批文件。
  const storage = useMarketStorage({ open, onDeleted: () => void state.check() });
  const { job } = state;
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
      // 内容只有五百出头，用窄档（620px）：760px 时分区标题行会把「标签」与「动作」撑开近 600px。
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
          <Button disabled={state.coverageLoading} onClick={() => void state.check()} size="compact" variant="quiet">
            {state.coverageLoading ? t("检查中…") : t("检查")}
          </Button>
        </div>
        {state.coverageError ? (
          <div className="settings-inspector-empty" role="alert">
            <strong>
              {state.coverage === null ? t("覆盖情况读取失败") : t("覆盖情况读取失败（下方是上一次读到的结果）")}
            </strong>
            <span>{formatErrorFact(state.coverageError)}</span>
          </div>
        ) : null}
        {state.coverage === null && !state.coverageError ? <CoveragePending /> : null}
        {state.coverage?.length === 0 ? (
          <div className="settings-inspector-empty">
            <strong>{t("自选中还没有交易对")}</strong>
            <span>{t("先在侧栏把交易对加入自选，这里才会列出可检查的行情数据。")}</span>
          </div>
        ) : null}
        {(state.coverage ?? []).length > 0 ? (
          <div className="settings-inspector-panel">
            {(state.coverage ?? []).map((item) => (
              <CoverageCard
                batch={probe.batch}
                item={item}
                key={item.symbol}
                onCancelProbe={probe.cancel}
                onProbe={(symbol, timeframes) => void probe.start(symbol, timeframes)}
              />
            ))}
          </div>
        ) : null}
      </section>

      <section className="grid gap-2">
        {state.canScopeFocus && focusSymbol ? (
          <div className="grid gap-1.5">
            <span className="type-label-sm text-text-secondary">{t("下载范围")}</span>
            <SegmentedControl
              ariaLabel={t("下载范围")}
              onValueChange={(value) => state.selectScope(value as MarketDownloadScope)}
              options={[
                { label: t("全部自选"), value: "all" },
                { label: t("仅 {symbol}", { symbol: focusSymbol }), value: "focus" },
              ]}
              size="compact"
              value={state.scope}
            />
          </div>
        ) : null}
        {state.hasExtendedTimeframes ? (
          <div className="grid gap-1.5">
            <span className="type-label-sm text-text-secondary">{t("周期档位")}</span>
            <SegmentedControl
              ariaLabel={t("周期档位")}
              onValueChange={(value) => state.selectTimeframeTier(value as MarketDownloadTimeframeTier)}
              options={[
                { label: t("常用大周期"), value: "core" },
                { label: t("全部周期"), value: "all" },
              ]}
              size="compact"
              value={state.timeframeTier}
            />
            <p className="m-0 type-body-xs text-text-secondary">
              {state.timeframeTier === "core"
                ? t("1h / 4h / 1d / 1w，覆盖研究态势舱与主力分析，下载更快。")
                : t("含 15m / 30m 等全部 {count} 个周期，适合短线细周期复盘。", {
                    count: state.allTimeframeCount,
                  })}
            </p>
          </div>
        ) : null}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="m-0 type-title-sm text-text-primary">{t("下载深度")}</h3>
          <Button
            aria-busy={state.starting}
            disabled={!state.canStart}
            onClick={() => void state.start()}
            size="compact"
          >
            {state.starting ? t("启动中…") : t("开始下载")}
          </Button>
        </div>
        <SegmentedControl
          ariaLabel={t("下载深度")}
          onValueChange={(value) => state.selectDepth(value as DepthSelection)}
          options={DEPTH_OPTIONS.map((option) => ({ ...option, label: t(option.label) }))}
          size="default"
          value={state.depthSelection ?? ""}
        />
        {state.depthSelection === "custom" ? (
          <TextInput
            className="settings-input"
            label={t("根数")}
            max={MARKET_DATA_BARS_MAX}
            min={MARKET_DATA_BARS_MIN}
            onChange={(event) => state.updateCustomBars(event.target.value)}
            step={1}
            type="number"
            value={state.customBars}
          />
        ) : null}
        <p className="m-0 type-body-xs text-text-secondary">
          {depthHint(state.depthSelection, state.customBars, state.customBarsValid)}
        </p>
        <p className="m-0 type-body-xs text-text-secondary">
          {state.symbolCount > 0
            ? state.scope === "focus" && focusSymbol
              ? t("将仅对 {symbol} × {timeframes} 个周期（共 {total} 段）下载所选深度。", {
                  symbol: focusSymbol,
                  timeframes: state.timeframeCount,
                  total: state.timeframeCount,
                })
              : t("将对上列 {symbols} 个交易对 × {timeframes} 个周期（共 {total} 段）下载所选深度。", {
                  symbols: state.symbolCount,
                  timeframes: state.timeframeCount,
                  total: state.symbolCount * state.timeframeCount,
                })
            : t("覆盖情况出来后才知道要下载哪些交易对。")}
        </p>
        {state.actionError ? (
          <p className="settings-feedback settings-feedback--error" role="alert">
            {formatErrorFact(state.actionError)}
          </p>
        ) : null}
      </section>

      {state.activeJobUnknown && !state.jobRunning ? (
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
          adoptedRunningJob={state.adoptedRunningJob}
          cancelRequested={state.cancelRequested}
          cancelling={state.cancelling}
          onCancel={() => void state.cancel()}
          syncError={state.syncError}
          syncing={state.syncing}
          onSyncNow={() => void state.syncNow()}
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
