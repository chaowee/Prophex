import type { AnalogPresetId } from "@/generated/gateway-contracts";
import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { OptionWallSvgChart } from "./ResearchCharts";
import type { ResearchPulseDetailProps } from "./research-pulse-detail-types";

const ANALOG_PRESET_OPTIONS: ReadonlyArray<{ id: AnalogPresetId; label: string }> = [
  { id: "extreme_oversold_volume", label: "极度超卖放量" },
  { id: "extreme_overbought_volume", label: "极度超买放量" },
  { id: "deep_drawdown", label: "深回撤样本" },
  { id: "volatility_squeeze", label: "低波挤压启动" },
  { id: "ma200_breakdown", label: "跌破 200 日线" },
];

export function ResearchPulseAnalogsPanel({
  cockpit,
  analogPreset,
  onAnalogPresetChange,
  syncJob,
  syncCancelling,
  fillingDaily,
  isRunning,
  onFillDailyHistory,
  onCancelSyncJob,
  onDeepDiveLens,
  onClose,
}: ResearchPulseDetailProps) {
  const t = useT();
  const language = useUiLanguage();
  const analogs = cockpit.historical_analogs;
  return (
    <>
      <div className="research-detail__head">
        <div>
          <h2>{t("{symbol} 历史周期样本基率与期权持仓墙", { symbol: cockpit.symbol })}</h2>
          <p className="research-detail__sub">{analogs.rule_description}</p>
        </div>
        <div className="research-detail__actions">
          {analogs.history_days_covered < 1800 || fillingDaily ? (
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
          {analogs.status === "ok" ? (
            <>
              <dl className="research-kv-grid">
                <div>
                  <dt>{t("样本数 / 覆盖天数")}</dt>
                  <dd>
                    {t("{samples} 次 / {days} 天", {
                      samples: analogs.sample_count,
                      days: analogs.history_days_covered.toLocaleString(),
                    })}
                  </dd>
                </div>
                <div>
                  <dt>{t("30 日胜率 / 中位收益")}</dt>
                  <dd>
                    {analogs.win_rate_30d_pct}% / {analogs.median_return_30d_pct}%
                  </dd>
                </div>
                <div>
                  <dt>{t("90 日胜率 / 中位收益")}</dt>
                  <dd>
                    {analogs.win_rate_90d_pct}% / {analogs.median_return_90d_pct}%
                  </dd>
                </div>
                <div>
                  <dt>{t("30 日二次回踩率")}</dt>
                  <dd>{analogs.retest_rate_30d_pct}%</dd>
                </div>
              </dl>
              {analogs.failed_sample_dates.length > 0 ? (
                <p className="research-card__hint">
                  {t("90 日走坏反例日期：{dates}", {
                    dates: joinList(language, analogs.failed_sample_dates.slice(0, 6)),
                  })}
                </p>
              ) : null}
            </>
          ) : analogs.status === "insufficient_history" ? (
            <p className="research-card__hint">
              {t("当前本地仅存 {days} 天日线（需至少 365 天），补齐 1D 历史后解锁。", {
                days: analogs.history_days_covered,
              })}
            </p>
          ) : (
            <p className="research-card__hint">
              {t("近 {days} 天仅命中 {count} 次样本（低于 5 次门槛）。", {
                days: analogs.history_days_covered,
                count: analogs.sample_count,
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
  );
}
