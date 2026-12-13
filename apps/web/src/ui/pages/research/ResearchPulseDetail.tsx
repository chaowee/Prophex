import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { AnalogPresetId, ResearchLensId, ResearchPulsePillar } from "@/generated/gateway-contracts";
import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatSpotPerpFlowState } from "@/ui/lib/report-state-labels";
import { Button } from "@/ui/primitives/button";

import {
  CorrelationShiftSvgChart,
  OptionWallSvgChart,
  SessionFlowSvgChart,
  VolumeProfileSvgChart,
} from "./ResearchCharts";
import { BREADTH_TAG_LABELS } from "./research-labels";
import type { ResearchCockpitResponse, ResearchSyncJob } from "./research-types";

export type { ResearchPulsePillar };

const ANALOG_PRESET_OPTIONS: ReadonlyArray<{ id: AnalogPresetId; label: string }> = [
  { id: "extreme_oversold_volume", label: "极度超卖放量" },
  { id: "extreme_overbought_volume", label: "极度超买放量" },
  { id: "deep_drawdown", label: "深回撤样本" },
  { id: "volatility_squeeze", label: "低波挤压启动" },
  { id: "ma200_breakdown", label: "跌破 200 日线" },
];

const LOOKBACK_OPTIONS: ReadonlyArray<{ days: 90 | 180 | 365; label: string }> = [
  { days: 90, label: "90 天" },
  { days: 180, label: "180 天" },
  { days: 365, label: "365 天" },
];

export interface ResearchPulseDetailProps {
  pillar: ResearchPulsePillar;
  cockpit: ResearchCockpitResponse;
  analogPreset: AnalogPresetId;
  onAnalogPresetChange: (preset: AnalogPresetId) => void;
  lookbackDays: 90 | 180 | 365;
  onLookbackDaysChange: (days: 90 | 180 | 365) => void;
  syncJob?: ResearchSyncJob | null;
  syncCancelling?: boolean;
  syncingMacro: boolean;
  fillingDaily: boolean;
  scanningBreadth: boolean;
  isRunning: boolean;
  onSyncMacro: (force?: boolean) => void;
  onFillDailyHistory: () => void;
  onScanBreadth: () => void;
  onCancelSyncJob?: () => void;
  onDeepDiveLens: (lens: ResearchLensId) => void;
  onClose: () => void;
  onAddAndInspectSymbol?: (sym: string) => void;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}

export function ResearchPulseDetail({
  pillar,
  cockpit,
  analogPreset,
  onAnalogPresetChange,
  lookbackDays,
  onLookbackDaysChange,
  syncJob = null,
  syncCancelling = false,
  syncingMacro,
  fillingDaily,
  scanningBreadth,
  isRunning,
  onSyncMacro,
  onFillDailyHistory,
  onScanBreadth,
  onCancelSyncJob,
  onDeepDiveLens,
  onClose,
  onAddAndInspectSymbol,
  onOpenMarketData,
}: ResearchPulseDetailProps) {
  const t = useT();
  const language = useUiLanguage();

  return (
    <section className="research-detail" data-testid={`research-detail-${pillar}`} aria-label={t("脉搏详情展开板")}>
      {pillar === "macro" ? (
        <>
          <div className="research-detail__head">
            <div>
              <h2>{t("宏观水龙头与跨资产相关性")}</h2>
              {cockpit.macro.summary ? <p className="research-detail__sub">{cockpit.macro.summary}</p> : null}
            </div>
            <div className="research-detail__actions">
              <Button size="dense" variant="quiet" disabled={syncingMacro} onClick={() => onSyncMacro(false)}>
                {syncingMacro
                  ? syncJob?.kind === "macro" && syncJob.detail
                    ? t("同步中 · {detail}", { detail: syncJob.detail })
                    : t("正在同步宏观…")
                  : t("同步宏观与期权")}
              </Button>
              {syncingMacro && onCancelSyncJob ? (
                <Button size="dense" variant="quiet" disabled={syncCancelling} onClick={onCancelSyncJob}>
                  {syncCancelling ? t("正在取消…") : t("取消")}
                </Button>
              ) : null}
              <Button size="dense" variant="quiet" disabled={isRunning} onClick={() => onDeepDiveLens("macro_regime")}>
                {t("以此出研报")}
              </Button>
              <Button size="dense" variant="quiet" onClick={onClose}>
                {t("收起")}
              </Button>
            </div>
          </div>
          <div className="research-detail__split">
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("跨资产 20D / 120D 相关性迁移")}</h3>
              </div>
              <CorrelationShiftSvgChart items={cockpit.macro.correlations} />
            </div>
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("美联储净流动性与核心宏观锚（FRED）")}</h3>
              </div>
              {cockpit.macro.metrics.length > 0 ? (
                <dl className="research-kv-grid">
                  {cockpit.macro.metrics.map((m) => {
                    const unitSuffix = m.unit === "%" ? "%" : m.unit ? ` ${m.unit}` : "";
                    return (
                      <div key={m.series_id}>
                        <dt>{m.label}</dt>
                        <dd>
                          {m.value ?? "--"}
                          {unitSuffix}
                          {m.change_20d ? ` (${m.change_20d})` : ""}
                          {m.percentile_252d !== null && m.percentile_252d !== undefined
                            ? ` · P${Math.round(m.percentile_252d)}`
                            : ""}
                        </dd>
                      </div>
                    );
                  })}
                </dl>
              ) : (
                <p className="research-chart__empty">{t("尚未缓存 FRED 宏观指标，同步后自动显示。")}</p>
              )}
            </div>
          </div>
        </>
      ) : null}

      {pillar === "structure" ? (
        <>
          <div className="research-detail__head">
            <div>
              <h2>{t("{symbol} 大周期筹码地形与全球时段主动流", { symbol: cockpit.symbol })}</h2>
              {cockpit.cycle_position?.ma200_deviation_pct !== null &&
              cockpit.cycle_position?.ma200_deviation_pct !== undefined ? (
                <p className="research-detail__sub">
                  {t("相对 MA200 偏离 {dev}% · 年内回撤 {dd} · 20日波动率 {rv}", {
                    dev: cockpit.cycle_position.ma200_deviation_pct.toFixed(1),
                    dd:
                      cockpit.cycle_position.drawdown_from_high_pct !== null &&
                      cockpit.cycle_position.drawdown_from_high_pct !== undefined
                        ? `${cockpit.cycle_position.drawdown_from_high_pct.toFixed(1)}%`
                        : "--",
                    rv:
                      cockpit.cycle_position.realized_vol_20d_pct !== null &&
                      cockpit.cycle_position.realized_vol_20d_pct !== undefined
                        ? `${cockpit.cycle_position.realized_vol_20d_pct.toFixed(1)}%`
                        : "--",
                  })}
                </p>
              ) : null}
            </div>
            <div className="research-detail__actions">
              <div className="research-chip-row" role="group" aria-label={t("筹码回看窗口")}>
                {LOOKBACK_OPTIONS.map((opt) => (
                  <Button
                    key={opt.days}
                    size="dense"
                    variant={lookbackDays === opt.days ? "solid" : "quiet"}
                    aria-pressed={lookbackDays === opt.days}
                    onClick={() => onLookbackDaysChange(opt.days)}
                  >
                    {t(opt.label)}
                  </Button>
                ))}
              </div>
              {cockpit.volume_profile.status !== "ok" && onOpenMarketData ? (
                <Button
                  size="dense"
                  variant="quiet"
                  onClick={() => onOpenMarketData({ focusSymbol: cockpit.symbol, scope: "focus" })}
                >
                  {t("下载历史行情")}
                </Button>
              ) : null}
              <Button
                size="dense"
                variant="quiet"
                disabled={isRunning}
                onClick={() => onDeepDiveLens("structure_base_rate")}
              >
                {t("以此出研报")}
              </Button>
              <Button size="dense" variant="quiet" onClick={onClose}>
                {t("收起")}
              </Button>
            </div>
          </div>
          <div className="research-detail__split">
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("长周期筹码分布")}</h3>
                {cockpit.volume_profile.current_in_lvn ? (
                  <span className="research-pill research-pill--warn">{t("处于 LVN 真空带")}</span>
                ) : null}
              </div>
              <VolumeProfileSvgChart data={cockpit.volume_profile} />
            </div>
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("亚 / 欧 / 美 UTC 时段主动净流（近 30 日）")}</h3>
              </div>
              <SessionFlowSvgChart data={cockpit.session_flow} />
            </div>
          </div>
        </>
      ) : null}

      {pillar === "analogs" ? (
        <>
          <div className="research-detail__head">
            <div>
              <h2>{t("{symbol} 历史周期样本基率与期权持仓墙", { symbol: cockpit.symbol })}</h2>
              <p className="research-detail__sub">{cockpit.historical_analogs.rule_description}</p>
            </div>
            <div className="research-detail__actions">
              {cockpit.historical_analogs.history_days_covered < 1800 || fillingDaily ? (
                <Button size="dense" variant="quiet" disabled={fillingDaily} onClick={onFillDailyHistory}>
                  {fillingDaily
                    ? syncJob?.kind === "daily_history" && syncJob.detail
                      ? t("补齐中 · {detail}", { detail: syncJob.detail })
                      : t("正在补齐 1D 历史…")
                    : t("补齐 1D 全历史")}
                </Button>
              ) : null}
              {fillingDaily && onCancelSyncJob ? (
                <Button size="dense" variant="quiet" disabled={syncCancelling} onClick={onCancelSyncJob}>
                  {syncCancelling ? t("正在取消…") : t("取消")}
                </Button>
              ) : null}
              <Button
                size="dense"
                variant="quiet"
                disabled={isRunning}
                onClick={() => onDeepDiveLens("structure_base_rate")}
              >
                {t("以此出研报")}
              </Button>
              <Button size="dense" variant="quiet" onClick={onClose}>
                {t("收起")}
              </Button>
            </div>
          </div>
          <div className="research-preset-bar" role="group" aria-label={t("历史样本预设")}>
            {ANALOG_PRESET_OPTIONS.map((opt) => (
              <Button
                key={opt.id}
                size="dense"
                variant={analogPreset === opt.id ? "solid" : "quiet"}
                aria-pressed={analogPreset === opt.id}
                onClick={() => onAnalogPresetChange(opt.id)}
              >
                {t(opt.label)}
              </Button>
            ))}
          </div>
          <div className="research-detail__split">
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("历史同特征客观基率")}</h3>
              </div>
              {cockpit.historical_analogs.status === "ok" ? (
                <>
                  <dl className="research-kv-grid">
                    <div>
                      <dt>{t("样本数 / 覆盖天数")}</dt>
                      <dd>
                        {t("{samples} 次 / {days} 天", {
                          samples: cockpit.historical_analogs.sample_count,
                          days: cockpit.historical_analogs.history_days_covered.toLocaleString(),
                        })}
                      </dd>
                    </div>
                    <div>
                      <dt>{t("30 日胜率 / 中位收益")}</dt>
                      <dd>
                        {cockpit.historical_analogs.win_rate_30d_pct}% /{" "}
                        {cockpit.historical_analogs.median_return_30d_pct}%
                      </dd>
                    </div>
                    <div>
                      <dt>{t("90 日胜率 / 中位收益")}</dt>
                      <dd>
                        {cockpit.historical_analogs.win_rate_90d_pct}% /{" "}
                        {cockpit.historical_analogs.median_return_90d_pct}%
                      </dd>
                    </div>
                    <div>
                      <dt>{t("30 日二次回踩率")}</dt>
                      <dd>{cockpit.historical_analogs.retest_rate_30d_pct}%</dd>
                    </div>
                  </dl>
                  {cockpit.historical_analogs.failed_sample_dates.length > 0 ? (
                    <p className="research-card__hint">
                      {t("90 日走坏反例日期：{dates}", {
                        dates: joinList(language, cockpit.historical_analogs.failed_sample_dates.slice(0, 6)),
                      })}
                    </p>
                  ) : null}
                </>
              ) : cockpit.historical_analogs.status === "insufficient_history" ? (
                <p className="research-card__hint">
                  {t("当前本地仅存 {days} 天日线（需至少 365 天），补齐 1D 历史后解锁。", {
                    days: cockpit.historical_analogs.history_days_covered,
                  })}
                </p>
              ) : (
                <p className="research-card__hint">
                  {t("近 {days} 天仅命中 {count} 次样本（低于 5 次门槛）。", {
                    days: cockpit.historical_analogs.history_days_covered,
                    count: cockpit.historical_analogs.sample_count,
                  })}
                </p>
              )}
            </div>
            <div className="research-detail__pane">
              <div className="research-detail__pane-head">
                <h3>{t("Deribit 期权持仓墙")}</h3>
              </div>
              <OptionWallSvgChart data={cockpit.option_wall} />
            </div>
          </div>
        </>
      ) : null}

      {pillar === "breadth" ? (
        <>
          <div className="research-detail__head">
            <div>
              <h2>{t("全市场广度与资金选美")}</h2>
              {cockpit.market_breadth.regime_note ? (
                <p className="research-detail__sub">{cockpit.market_breadth.regime_note}</p>
              ) : null}
            </div>
            <div className="research-detail__actions">
              <Button size="dense" variant="quiet" disabled={scanningBreadth} onClick={onScanBreadth}>
                {scanningBreadth
                  ? syncJob?.kind === "breadth" && syncJob.detail
                    ? t("扫描中 · {detail}", { detail: syncJob.detail })
                    : t("正在扫描全市场…")
                  : t("扫描全市场广度")}
              </Button>
              {scanningBreadth && onCancelSyncJob ? (
                <Button size="dense" variant="quiet" disabled={syncCancelling} onClick={onCancelSyncJob}>
                  {syncCancelling ? t("正在取消…") : t("取消")}
                </Button>
              ) : null}
              <Button
                size="dense"
                variant="quiet"
                disabled={isRunning}
                onClick={() => onDeepDiveLens("market_rotation")}
              >
                {t("以此出研报")}
              </Button>
              <Button size="dense" variant="quiet" onClick={onClose}>
                {t("收起")}
              </Button>
            </div>
          </div>
          <div className="research-detail__single-pane">
            {cockpit.market_breadth.status === "ok" && cockpit.market_breadth.candidates.length > 0 ? (
              <ul className="research-breadth-list">
                {cockpit.market_breadth.candidates.slice(0, 8).map((cand) => {
                  const metaParts = [
                    t(BREADTH_TAG_LABELS[cand.tag]),
                    t("24小时 {chg}%", {
                      chg: `${cand.change_24h_pct >= 0 ? "+" : ""}${cand.change_24h_pct.toFixed(1)}`,
                    }),
                  ];
                  if (cand.rs_7d_vs_btc_pct !== null && cand.rs_7d_vs_btc_pct !== undefined) {
                    metaParts.push(
                      t("7日相对强弱 {rs}%", {
                        rs: `${cand.rs_7d_vs_btc_pct >= 0 ? "+" : ""}${cand.rs_7d_vs_btc_pct.toFixed(1)}`,
                      }),
                    );
                  }
                  if (cand.rvol_20d !== null && cand.rvol_20d !== undefined) {
                    metaParts.push(t("量比 {rvol}x", { rvol: cand.rvol_20d }));
                  }
                  if (cand.spot_perp_state && cand.spot_perp_state !== "unavailable") {
                    metaParts.push(formatSpotPerpFlowState(cand.spot_perp_state, language));
                  }
                  return (
                    <li key={cand.symbol} className="research-breadth-list__row">
                      <div>
                        <strong>{cand.symbol}</strong>
                        <span className="research-breadth-list__meta">{metaParts.join(" · ")}</span>
                      </div>
                      {!cand.in_watchlist && onAddAndInspectSymbol ? (
                        <Button size="dense" variant="quiet" onClick={() => onAddAndInspectSymbol(cand.symbol)}>
                          {t("加入自选并看图")}
                        </Button>
                      ) : (
                        <span className="research-pill">{t("已在自选")}</span>
                      )}
                    </li>
                  );
                })}
              </ul>
            ) : cockpit.market_breadth.status === "ok" ? (
              <p className="research-card__hint">{t("本次扫描未检出达标候选。")}</p>
            ) : cockpit.market_breadth.status === "region_restricted" ? (
              <p className="research-card__hint">
                {t(
                  "Binance 合约全市场接口在当前出口受限（HTTP 451），切换至台湾或非受限欧洲节点后可重新扫描；其余本地研究算子不受影响。",
                )}
              </p>
            ) : cockpit.market_breadth.status === "rate_limited" ? (
              <p className="research-card__hint">
                {t("Binance 合约全市场接口触发限流，请稍后再试或切换代理节点后重扫。")}
              </p>
            ) : cockpit.market_breadth.status === "upstream_unavailable" ? (
              <p className="research-card__hint" role="alert">
                {cockpit.market_breadth.error_detail
                  ? t("全市场扫描失败：{detail}（请检查网络出口后重试）。", {
                      detail: cockpit.market_breadth.error_detail,
                    })
                  : t("全市场扫描失败，请检查网络出口后重试。")}
              </p>
            ) : (
              <p className="research-card__hint">{t("内存瞬时扫描，不写入本地行情库。")}</p>
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
