import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import { CorrelationShiftSvgChart } from "./ResearchCharts";
import type { ResearchPulseDetailProps } from "./research-pulse-detail-types";

export function ResearchPulseMacroPanel({
  cockpit,
  syncJob,
  syncCancelling,
  syncingMacro,
  isRunning,
  onSyncMacro,
  onCancelSyncJob,
  onDeepDiveLens,
  onClose,
}: ResearchPulseDetailProps) {
  const t = useT();
  return (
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
  );
}
