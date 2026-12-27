import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { SessionFlowSvgChart, VolumeProfileSvgChart } from "./ResearchCharts";
import type { ResearchPulseDetailProps } from "./research-pulse-detail-types";

const LOOKBACK_OPTIONS: ReadonlyArray<{ days: 90 | 180 | 365; label: string }> = [
  { days: 90, label: "90 天" },
  { days: 180, label: "180 天" },
  { days: 365, label: "365 天" },
];

export function ResearchPulseStructurePanel({
  cockpit,
  lookbackDays,
  onLookbackDaysChange,
  isRunning,
  onDeepDiveLens,
  onClose,
  onOpenMarketData,
}: ResearchPulseDetailProps) {
  const t = useT();
  const cycle = cockpit.cycle_position;
  return (
    <>
      <div className="research-detail__head">
        <div>
          <h2>{t("{symbol} 大周期筹码地形与全球时段主动流", { symbol: cockpit.symbol })}</h2>
          {cycle?.ma200_deviation_pct !== null && cycle?.ma200_deviation_pct !== undefined ? (
            <p className="research-detail__sub">
              {t("相对 MA200 偏离 {dev}% · 年内回撤 {dd} · 20日波动率 {rv}", {
                dev: cycle.ma200_deviation_pct.toFixed(1),
                dd:
                  cycle.drawdown_from_high_pct !== null && cycle.drawdown_from_high_pct !== undefined
                    ? `${cycle.drawdown_from_high_pct.toFixed(1)}%`
                    : "--",
                rv:
                  cycle.realized_vol_20d_pct !== null && cycle.realized_vol_20d_pct !== undefined
                    ? `${cycle.realized_vol_20d_pct.toFixed(1)}%`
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
  );
}
