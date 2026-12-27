import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, ChevronDown } from "lucide-react";

import type { AnalogPresetId, ResearchLensId, ResearchPulsePillar } from "@/generated/gateway-contracts";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { PulseMicroMeter } from "./ResearchCharts";
import { ResearchHeaderBar } from "./ResearchHeaderBar";
import { ResearchPulseDetail } from "./ResearchPulseDetail";
import { ResearchWarmupBanner, type ResearchCockpitWarmupConfig } from "./ResearchWarmupBanner";
import { buildPulseSummaryModel } from "./research-cockpit-model";
import { FOCUSED_LENS_OPTIONS, MACRO_PRESSURE_LABELS } from "./research-labels";
import type { ResearchCockpitResponse, ResearchSyncJob } from "@/generated/gateway-response-contracts";

interface ResearchCockpitSelectionProps {
  focusSymbol: string | null;
  onFocusSymbolChange: (symbol: string | null) => void;
  watchlistSymbols: string[];
  marketRuntimeAlert?: string | null;
}

interface ResearchCockpitDataProps {
  cockpit: ResearchCockpitResponse | null;
  loading: boolean;
  analogPreset: AnalogPresetId;
  onAnalogPresetChange: (preset: AnalogPresetId) => void;
  lookbackDays: 90 | 180 | 365;
  onLookbackDaysChange: (days: 90 | 180 | 365) => void;
  webEnabled: boolean;
  onWebEnabledChange: (next: boolean) => void;
  warmup?: ResearchCockpitWarmupConfig;
}

interface ResearchCockpitSyncProps {
  syncJob?: ResearchSyncJob | null;
  syncCancelling?: boolean;
  syncPollError?: boolean;
  syncingMacro: boolean;
  fillingDaily: boolean;
  scanningBreadth: boolean;
  onSyncMacro: (force?: boolean) => void;
  onRequestForceSyncMacro?: () => void;
  onFillDailyHistory: () => void;
  onScanBreadth: () => void;
  onCancelSyncJob?: () => void;
}

interface ResearchCockpitRunProps {
  isRunning: boolean;
  onStartRun: (lens: ResearchLensId, question?: string) => void;
  onCopyExternalBundle: () => void;
  onOpenImportModal: () => void;
  onAddAndInspectSymbol?: (sym: string) => void;
}

interface ResearchCockpitViewProps {
  selection: ResearchCockpitSelectionProps;
  data: ResearchCockpitDataProps;
  sync: ResearchCockpitSyncProps;
  run: ResearchCockpitRunProps;
}

export function ResearchCockpitView({ selection, data, sync, run }: ResearchCockpitViewProps) {
  const { focusSymbol, onFocusSymbolChange, watchlistSymbols, marketRuntimeAlert = null } = selection;
  const {
    cockpit,
    loading,
    analogPreset,
    onAnalogPresetChange,
    lookbackDays,
    onLookbackDaysChange,
    webEnabled,
    onWebEnabledChange,
    warmup,
  } = data;
  const {
    syncJob = null,
    syncCancelling = false,
    syncPollError = false,
    syncingMacro,
    fillingDaily,
    scanningBreadth,
    onSyncMacro,
    onRequestForceSyncMacro,
    onFillDailyHistory,
    onScanBreadth,
    onCancelSyncJob,
  } = sync;
  const { isRunning, onStartRun, onCopyExternalBundle, onOpenImportModal, onAddAndInspectSymbol } = run;
  const t = useT();
  const [expandedPillar, setExpandedPillar] = useState<ResearchPulsePillar | null>("structure");
  const userToggledPillarRef = useRef(false);
  const pulseSheetRef = useRef<HTMLDivElement | null>(null);
  const [dismissedTrippedNotice, setDismissedTrippedNotice] = useState<string | null>(null);

  useEffect(() => {
    if (userToggledPillarRef.current || !cockpit) return;
    if (cockpit.volume_profile.status !== "ok" && cockpit.macro.metrics.length > 0) {
      setExpandedPillar("macro");
    }
  }, [cockpit]);

  const pulse = buildPulseSummaryModel(cockpit, t);

  const togglePillar = (pillar: ResearchPulsePillar) => {
    userToggledPillarRef.current = true;
    setExpandedPillar((prev) => (prev === pillar ? null : pillar));
  };

  const inspectSignalPillar = (pillar: ResearchPulsePillar) => {
    userToggledPillarRef.current = true;
    setExpandedPillar(pillar);
    pulseSheetRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  };

  const showTrippedNotice =
    Boolean(cockpit?.tripped_anchor_notice) && cockpit?.tripped_anchor_notice !== dismissedTrippedNotice;
  const activeSymbol = cockpit?.symbol ?? focusSymbol ?? "BTCUSDT";
  const symbolNeedsHistory = Boolean(
    cockpit &&
    (cockpit.volume_profile.status !== "ok" ||
      cockpit.historical_analogs.status === "insufficient_history" ||
      (warmup?.coldSymbols.includes(activeSymbol) ?? false)),
  );

  return (
    <div className="research-cockpit" data-testid="research-cockpit">
      <ResearchHeaderBar
        focusSymbol={focusSymbol}
        onFocusSymbolChange={onFocusSymbolChange}
        watchlistSymbols={watchlistSymbols}
        sources={cockpit?.macro.sources ?? []}
        marketRuntimeAlert={marketRuntimeAlert}
        webEnabled={webEnabled}
        onWebEnabledChange={onWebEnabledChange}
        syncJob={syncJob}
        syncCancelling={syncCancelling}
        syncPollError={syncPollError}
        syncingMacro={syncingMacro}
        onSyncMacro={onSyncMacro}
        onRequestForceSyncMacro={onRequestForceSyncMacro}
        onCancelSyncJob={onCancelSyncJob}
        onCopyExternalBundle={onCopyExternalBundle}
        onOpenImportModal={onOpenImportModal}
      />

      {warmup ? (
        <ResearchWarmupBanner
          symbol={activeSymbol}
          marketLiveReady={warmup.marketLiveReady}
          jobRunning={warmup.jobRunning}
          showGlobalColdStrip={warmup.showGlobalColdStrip}
          symbolNeedsHistory={symbolNeedsHistory}
          startingQuickWarmup={warmup.startingQuickWarmup}
          onQuickWarmup={warmup.onQuickWarmup}
          onDismissGlobal={warmup.onDismissGlobal}
          onOpenMarketData={warmup.onOpenMarketData}
        />
      ) : null}

      {showTrippedNotice && cockpit?.tripped_anchor_notice ? (
        <div className="research-anchor-alert" role="status">
          <span>{cockpit.tripped_anchor_notice}</span>
          <Button
            size="dense"
            variant="quiet"
            onClick={() => setDismissedTrippedNotice(cockpit.tripped_anchor_notice ?? null)}
          >
            {t("关闭")}
          </Button>
        </div>
      ) : null}

      <section className="research-pulse-section" aria-label={t("今日大盘脉搏")}>
        <div className="research-section-bar">
          <h2 className="research-section-bar__title">{t("今日大盘脉搏")}</h2>
        </div>

        {loading && !cockpit ? (
          <p className="research-cockpit__loading shimmer-text" role="status">
            {t("正在计算本地确定性态势舱…")}
          </p>
        ) : (
          <div className="research-pulse-sheet" ref={pulseSheetRef}>
            <div className="research-pulse-grid">
              <button
                type="button"
                className={`research-pulse-card${expandedPillar === "macro" ? " is-active" : ""}`}
                aria-expanded={expandedPillar === "macro"}
                onClick={() => togglePillar("macro")}
              >
                <div className="research-pulse-card__top">
                  <span className="research-pulse-card__label">{t("宏观水龙头")}</span>
                  <span className="research-pulse-card__meta">
                    <span className="research-status-tag">
                      <span className={`research-dot research-dot--${pulse.macroTone}`} aria-hidden="true" />
                      <span>{t(MACRO_PRESSURE_LABELS[cockpit?.macro.pressure ?? "unknown"])}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{pulse.macroMetricHeadline}</strong>
                <span className="research-pulse-card__sub">
                  {cockpit?.macro.summary ?? t("FRED 与跨资产日线未缓存")}
                </span>
                <PulseMicroMeter pct={pulse.macroMeterPct} tone={pulse.macroTone} showMidTick />
              </button>

              <button
                type="button"
                className={`research-pulse-card${expandedPillar === "structure" ? " is-active" : ""}`}
                aria-expanded={expandedPillar === "structure"}
                onClick={() => togglePillar("structure")}
              >
                <div className="research-pulse-card__top">
                  <span className="research-pulse-card__label">{t("大盘筹码与资金流")}</span>
                  <span className="research-pulse-card__meta">
                    <span className="research-status-tag">
                      <span className={`research-dot research-dot--${pulse.structureTone}`} aria-hidden="true" />
                      <span>{cockpit?.symbol ?? "BTCUSDT"}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{pulse.structureHeadline}</strong>
                <span className="research-pulse-card__sub">{pulse.structureSub}</span>
                <PulseMicroMeter centeredDelta={pulse.structureFlowDelta} tone={pulse.structureTone} />
              </button>

              <button
                type="button"
                className={`research-pulse-card${expandedPillar === "analogs" ? " is-active" : ""}`}
                aria-expanded={expandedPillar === "analogs"}
                onClick={() => togglePillar("analogs")}
              >
                <div className="research-pulse-card__top">
                  <span className="research-pulse-card__label">{t("周期基率与期权墙")}</span>
                  <span className="research-pulse-card__meta">
                    <span className="research-status-tag">
                      <span className={`research-dot research-dot--${pulse.analogTone}`} aria-hidden="true" />
                      <span>{pulse.analogBadge}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{pulse.analogHeadline}</strong>
                <span className="research-pulse-card__sub">{pulse.analogSub}</span>
                <PulseMicroMeter pct={pulse.analogMeterPct} tone={pulse.analogTone} showMidTick />
              </button>

              <button
                type="button"
                className={`research-pulse-card${expandedPillar === "breadth" ? " is-active" : ""}`}
                aria-expanded={expandedPillar === "breadth"}
                onClick={() => togglePillar("breadth")}
              >
                <div className="research-pulse-card__top">
                  <span className="research-pulse-card__label">{t("全市场广度与轮动")}</span>
                  <span className="research-pulse-card__meta">
                    <span className="research-status-tag">
                      <span className={`research-dot research-dot--${pulse.breadthTone}`} aria-hidden="true" />
                      <span>{pulse.breadthBadge}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{pulse.breadthHeadline}</strong>
                <span className="research-pulse-card__sub">{pulse.breadthSub}</span>
                <PulseMicroMeter pct={pulse.breadthMeterPct} tone={pulse.breadthTone} showMidTick />
              </button>
            </div>

            {expandedPillar && cockpit ? (
              <ResearchPulseDetail
                pillar={expandedPillar}
                cockpit={cockpit}
                analogPreset={analogPreset}
                onAnalogPresetChange={onAnalogPresetChange}
                lookbackDays={lookbackDays}
                onLookbackDaysChange={onLookbackDaysChange}
                syncJob={syncJob}
                syncCancelling={syncCancelling}
                syncingMacro={syncingMacro}
                fillingDaily={fillingDaily}
                scanningBreadth={scanningBreadth}
                isRunning={isRunning}
                onSyncMacro={onSyncMacro}
                onFillDailyHistory={onFillDailyHistory}
                onScanBreadth={onScanBreadth}
                onCancelSyncJob={onCancelSyncJob}
                onDeepDiveLens={(lens) => onStartRun(lens)}
                onClose={() => {
                  userToggledPillarRef.current = true;
                  setExpandedPillar(null);
                }}
                onAddAndInspectSymbol={onAddAndInspectSymbol}
                onOpenMarketData={warmup?.onOpenMarketData}
              />
            ) : null}
          </div>
        )}

        {cockpit?.suggested_topics && cockpit.suggested_topics.length > 0 ? (
          <div className="research-signals" aria-label={t("当前盘面异常信号")}>
            <div className="research-section-bar">
              <h2 className="research-section-bar__title">{t("当前盘面异常信号")}</h2>
            </div>
            <div className="research-signals__list">
              {cockpit.suggested_topics.map((topic) => (
                <div key={topic.topic_id} className="research-signal-row">
                  <button
                    type="button"
                    className="research-signal-row__inspect"
                    aria-expanded={expandedPillar === topic.pillar}
                    onClick={() => inspectSignalPillar(topic.pillar)}
                  >
                    <span className="research-dot research-dot--warn" aria-hidden="true" />
                    <span className="research-signal-row__copy">
                      <strong>{topic.title}</strong>
                      <span>{topic.rationale}</span>
                    </span>
                    <span className="research-signal-row__view">{t("查看图表")}</span>
                  </button>
                  <Button
                    type="button"
                    size="dense"
                    variant="quiet"
                    className="research-signal-row__run"
                    disabled={isRunning}
                    onClick={() => onStartRun(topic.lens, topic.prompt)}
                  >
                    {t("以此出研报")}
                  </Button>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </section>

      <section className="research-briefing-section" aria-label={t("一键战略研报")}>
        <div className="research-hero-card" data-testid="panoramic-hero-card">
          <div className="research-hero-card__copy">
            <h2>{t("全维战略大盘研报")}</h2>
            <p>{t("综合宏观、筹码、基率与广度，输出 2–8 周战略基线。")}</p>
          </div>
          <div className="research-hero-card__controls">
            <Button
              type="button"
              size="default"
              variant="solid"
              disabled={isRunning}
              onClick={() => onStartRun("panoramic_macro")}
            >
              {isRunning ? t("正在生成研报…") : t("生成全维战略研报")}
            </Button>
          </div>
        </div>

        <div className="research-lens-section">
          <div className="research-section-bar">
            <h2 className="research-section-bar__title">{t("单维专题深研")}</h2>
          </div>
          <div className="research-lens-strip">
            {FOCUSED_LENS_OPTIONS.map((item) => (
              <button
                key={item.id}
                type="button"
                className="research-lens-cell"
                disabled={isRunning}
                onClick={() => onStartRun(item.id)}
              >
                <span className="research-lens-cell__head">
                  <strong className="research-lens-cell__title">{t(item.title)}</strong>
                  <ArrowUpRight size={14} className="research-lens-cell__arrow" aria-hidden="true" />
                </span>
                <span className="research-lens-cell__desc">{t(item.subtitle)}</span>
                <span className="research-lens-cell__action">{t("发起研报")}</span>
              </button>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
