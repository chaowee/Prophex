import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatSpotPerpFlowState } from "@/ui/lib/report-state-labels";
import { Button } from "@/ui/primitives/button";

import { BREADTH_TAG_LABELS } from "./research-labels";
import type { ResearchPulseDetailProps } from "./research-pulse-detail-types";

export function ResearchPulseBreadthPanel({
  cockpit,
  syncJob,
  syncCancelling,
  scanningBreadth,
  isRunning,
  onScanBreadth,
  onCancelSyncJob,
  onDeepDiveLens,
  onClose,
  onAddAndInspectSymbol,
}: ResearchPulseDetailProps) {
  const t = useT();
  const language = useUiLanguage();
  const breadth = cockpit.market_breadth;
  return (
    <>
      <div className="research-detail__head">
        <div>
          <h2>{t("全市场广度与资金选美")}</h2>
          {breadth.regime_note ? <p className="research-detail__sub">{breadth.regime_note}</p> : null}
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
          <Button size="dense" variant="quiet" disabled={isRunning} onClick={() => onDeepDiveLens("market_rotation")}>
            {t("以此出研报")}
          </Button>
          <Button size="dense" variant="quiet" onClick={onClose}>
            {t("收起")}
          </Button>
        </div>
      </div>
      <div className="research-detail__single-pane">
        {breadth.status === "ok" && breadth.candidates.length > 0 ? (
          <ul className="research-breadth-list">
            {breadth.candidates.slice(0, 8).map((cand) => {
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
        ) : breadth.status === "ok" ? (
          <p className="research-card__hint">{t("本次扫描未检出达标候选。")}</p>
        ) : breadth.status === "region_restricted" ? (
          <p className="research-card__hint">
            {t(
              "Binance 合约全市场接口在当前出口受限（HTTP 451），切换至台湾或非受限欧洲节点后可重新扫描；其余本地研究算子不受影响。",
            )}
          </p>
        ) : breadth.status === "rate_limited" ? (
          <p className="research-card__hint">{t("Binance 合约全市场接口触发限流，请稍后再试或切换代理节点后重扫。")}</p>
        ) : breadth.status === "upstream_unavailable" ? (
          <p className="research-card__hint" role="alert">
            {breadth.error_detail
              ? t("全市场扫描失败：{detail}（请检查网络出口后重试）。", { detail: breadth.error_detail })
              : t("全市场扫描失败，请检查网络出口后重试。")}
          </p>
        ) : (
          <p className="research-card__hint">{t("内存瞬时扫描，不写入本地行情库。")}</p>
        )}
      </div>
    </>
  );
}
