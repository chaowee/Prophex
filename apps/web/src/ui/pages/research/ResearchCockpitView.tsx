import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, ChevronDown } from "lucide-react";

import type { AnalogPresetId, ResearchLensId, ResearchPulsePillar } from "@/generated/gateway-contracts";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { PulseMicroMeter } from "./ResearchCharts";
import { ResearchHeaderBar } from "./ResearchHeaderBar";
import { ResearchPulseDetail } from "./ResearchPulseDetail";
import { ResearchWarmupBanner, type ResearchCockpitWarmupConfig } from "./ResearchWarmupBanner";
import { FOCUSED_LENS_OPTIONS, MACRO_PRESSURE_LABELS, macroPressureTone, type SemanticTone } from "./research-labels";
import { RESEARCH_SOURCE_HEALTH_LABELS, type ResearchCockpitResponse } from "./research-types";

export interface ResearchCockpitViewProps {
  focusSymbol: string | null;
  onFocusSymbolChange: (symbol: string | null) => void;
  watchlistSymbols: string[];
  marketRuntimeAlert?: string | null;
  cockpit: ResearchCockpitResponse | null;
  loading: boolean;
  analogPreset: AnalogPresetId;
  onAnalogPresetChange: (preset: AnalogPresetId) => void;
  lookbackDays: 90 | 180 | 365;
  onLookbackDaysChange: (days: 90 | 180 | 365) => void;
  webEnabled: boolean;
  onWebEnabledChange: (next: boolean) => void;
  syncingMacro: boolean;
  fillingDaily: boolean;
  scanningBreadth: boolean;
  isRunning: boolean;
  onSyncMacro: () => void;
  onFillDailyHistory: () => void;
  onScanBreadth: () => void;
  onStartRun: (lens: ResearchLensId, question?: string) => void;
  onCopyExternalBundle: () => void;
  onOpenImportModal: () => void;
  onAddAndInspectSymbol?: (sym: string) => void;
  warmup?: ResearchCockpitWarmupConfig;
}

export function ResearchCockpitView({
  focusSymbol,
  onFocusSymbolChange,
  watchlistSymbols,
  marketRuntimeAlert = null,
  cockpit,
  loading,
  analogPreset,
  onAnalogPresetChange,
  lookbackDays,
  onLookbackDaysChange,
  webEnabled,
  onWebEnabledChange,
  syncingMacro,
  fillingDaily,
  scanningBreadth,
  isRunning,
  onSyncMacro,
  onFillDailyHistory,
  onScanBreadth,
  onStartRun,
  onCopyExternalBundle,
  onOpenImportModal,
  onAddAndInspectSymbol,
  warmup,
}: ResearchCockpitViewProps) {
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

  const macroTone: SemanticTone = macroPressureTone(cockpit?.macro.pressure);
  const macroMetricHeadline = (() => {
    const nl = cockpit?.macro.metrics.find((m) => m.series_id === "FED_NET_LIQ");
    if (nl?.value) return `${t("净流动性")} ${nl.value} ${nl.unit ?? ""}`.trim();
    const tips = cockpit?.macro.metrics.find((m) => m.series_id === "DFII10");
    if (tips?.value) return `10Y TIPS ${tips.value}%`;
    return t("尚未同步");
  })();

  const structureTone: SemanticTone = (() => {
    const vp = cockpit?.volume_profile;
    if (!vp || vp.status !== "ok") return "neutral";
    if (vp.current_in_lvn) return "warn";
    if (cockpit?.session_flow.dominant_side === "buy") return "bull";
    if (cockpit?.session_flow.dominant_side === "sell") return "bear";
    return "neutral";
  })();

  const structureHeadline = (() => {
    const vp = cockpit?.volume_profile;
    if (!vp || vp.status !== "ok" || !vp.poc_price || !vp.current_price) return t("待读取本地筹码");
    if (vp.current_in_lvn) return t("处于 LVN 真空带");
    const gap = ((vp.current_price - vp.poc_price) / vp.poc_price) * 100;
    return `${gap >= 0 ? t("高于") : t("低于")} POC ${Math.abs(gap).toFixed(1)}%`;
  })();

  const structureSub = (() => {
    const sf = cockpit?.session_flow;
    if (!sf || sf.status !== "ok") return t("主动流数据不足");
    return `${sf.dominant_session ?? t("全时段")} · ${
      sf.dominant_side === "buy" ? t("偏主动买盘") : sf.dominant_side === "sell" ? t("偏主动卖压") : t("多空均衡")
    }`;
  })();

  const analogTone: SemanticTone = (() => {
    const an = cockpit?.historical_analogs;
    if (!an || an.status !== "ok") return "neutral";
    if ((an.retest_rate_30d_pct ?? 0) >= 65) return "warn";
    if ((an.win_rate_30d_pct ?? 0) >= 55) return "bull";
    return "neutral";
  })();

  const analogHeadline = (() => {
    const an = cockpit?.historical_analogs;
    if (!an) return "--";
    if (an.status === "ok" && an.win_rate_30d_pct !== null && an.win_rate_30d_pct !== undefined) {
      return t("30D 胜率 {pct}%", { pct: an.win_rate_30d_pct });
    }
    if (an.status === "insufficient_history") return t("需补齐 1D 历史");
    return t("样本不足");
  })();

  const analogSub = (() => {
    const an = cockpit?.historical_analogs;
    if (!an) return "--";
    if (an.status === "ok" && an.retest_rate_30d_pct !== null && an.retest_rate_30d_pct !== undefined) {
      return t("{n} 次样本 · 30D 二探率 {retest}%", { n: an.sample_count, retest: an.retest_rate_30d_pct });
    }
    return t("已覆盖 {days} 天日线", { days: an.history_days_covered });
  })();

  const breadthTone: SemanticTone = (() => {
    const br = cockpit?.market_breadth;
    if (!br || br.status === "not_scanned") return "neutral";
    if (br.status === "region_restricted" || br.status === "rate_limited" || br.status === "upstream_unavailable") {
      return "warn";
    }
    if (br.status === "ok") {
      if ((br.advancing_pct ?? 0) >= 60) return "bull";
      if ((br.advancing_pct ?? 100) <= 35) return "bear";
    }
    return "neutral";
  })();

  const breadthBadge = (() => {
    const status = cockpit?.market_breadth.status;
    if (status === "ok") return t("已扫描");
    if (status === "region_restricted") return t("出口受限");
    if (status === "rate_limited") return t("限流冷却");
    if (status === "upstream_unavailable") return t("扫描失败");
    return t("内存按需");
  })();

  const breadthHeadline = (() => {
    const br = cockpit?.market_breadth;
    if (!br || br.status === "not_scanned") return t("尚未扫描");
    if (br.status === "ok" && br.advancing_pct !== null && br.advancing_pct !== undefined) {
      return t("上涨占比 {pct}%", { pct: br.advancing_pct });
    }
    if (br.status === "region_restricted") return t("当前出口受限");
    if (br.status === "rate_limited") return t("上游限流冷却");
    return t("扫描失败");
  })();

  const breadthSub = (() => {
    const br = cockpit?.market_breadth;
    if (br?.status === "ok" && br.btc_volume_share_pct !== null && br.btc_volume_share_pct !== undefined) {
      return t("BTC 成交占比 {pct}%", { pct: br.btc_volume_share_pct });
    }
    if (br?.status === "region_restricted" || br?.status === "rate_limited" || br?.status === "upstream_unavailable") {
      return t("点击重试或检查网络出口");
    }
    return t("按需内存扫描");
  })();

  const macroMeterPct = (() => {
    const nl = cockpit?.macro.metrics.find((m) => m.series_id === "FED_NET_LIQ");
    if (nl?.percentile_252d !== null && nl?.percentile_252d !== undefined) return nl.percentile_252d;
    const tips = cockpit?.macro.metrics.find((m) => m.series_id === "DFII10");
    return tips?.percentile_252d ?? null;
  })();

  const structureFlowDelta = (() => {
    const sessions = cockpit?.session_flow.sessions ?? [];
    if (cockpit?.session_flow.status !== "ok" || sessions.length === 0) return null;
    const ratios = sessions
      .map((row) => row.buy_ratio)
      .filter((r): r is number => r !== null && r !== undefined && Number.isFinite(r));
    if (ratios.length === 0) return null;
    const avg = ratios.reduce((acc, v) => acc + v, 0) / ratios.length;
    return avg - 0.5;
  })();

  const analogMeterPct =
    cockpit?.historical_analogs.status === "ok" ? cockpit.historical_analogs.win_rate_30d_pct : null;
  const breadthMeterPct = cockpit?.market_breadth.status === "ok" ? cockpit.market_breadth.advancing_pct : null;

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
        syncingMacro={syncingMacro}
        onSyncMacro={onSyncMacro}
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
                      <span className={`research-dot research-dot--${macroTone}`} aria-hidden="true" />
                      <span>{t(MACRO_PRESSURE_LABELS[cockpit?.macro.pressure ?? "unknown"])}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{macroMetricHeadline}</strong>
                <span className="research-pulse-card__sub">
                  {cockpit?.macro.summary ?? t("FRED 与跨资产日线未缓存")}
                </span>
                <PulseMicroMeter pct={macroMeterPct} tone={macroTone} showMidTick />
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
                      <span className={`research-dot research-dot--${structureTone}`} aria-hidden="true" />
                      <span>{cockpit?.symbol ?? "BTCUSDT"}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{structureHeadline}</strong>
                <span className="research-pulse-card__sub">{structureSub}</span>
                <PulseMicroMeter centeredDelta={structureFlowDelta} tone={structureTone} />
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
                      <span className={`research-dot research-dot--${analogTone}`} aria-hidden="true" />
                      <span>
                        {cockpit?.option_wall.status === "ok" || cockpit?.option_wall.status === "cached"
                          ? t("期权就绪")
                          : t(RESEARCH_SOURCE_HEALTH_LABELS[cockpit?.option_wall.status ?? "never_synced"])}
                      </span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{analogHeadline}</strong>
                <span className="research-pulse-card__sub">{analogSub}</span>
                <PulseMicroMeter pct={analogMeterPct} tone={analogTone} showMidTick />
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
                      <span className={`research-dot research-dot--${breadthTone}`} aria-hidden="true" />
                      <span>{breadthBadge}</span>
                    </span>
                    <ChevronDown size={13} className="research-pulse-card__chevron" aria-hidden="true" />
                  </span>
                </div>
                <strong className="research-pulse-card__value tabular-nums">{breadthHeadline}</strong>
                <span className="research-pulse-card__sub">{breadthSub}</span>
                <PulseMicroMeter pct={breadthMeterPct} tone={breadthTone} showMidTick />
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
                syncingMacro={syncingMacro}
                fillingDaily={fillingDaily}
                scanningBreadth={scanningBreadth}
                isRunning={isRunning}
                onSyncMacro={onSyncMacro}
                onFillDailyHistory={onFillDailyHistory}
                onScanBreadth={onScanBreadth}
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
