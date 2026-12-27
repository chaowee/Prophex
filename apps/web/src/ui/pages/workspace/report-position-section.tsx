import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";

import { LevelRows } from "./report-level-rows";
import type { ReportPositionResult } from "@/generated/gateway-response-contracts";
import { formatReportNumber } from "@/ui/domains/report/report-numbers";
import { formatPositionWatchReason } from "./report-structure-labels";

/** 报告仓位换算明细：如实列出本金、风险上限与建议仓位，仅观察时说明原因而不渲染占位 0。 */
export function ReportPositionSection({ position }: { position: ReportPositionResult }) {
  const t = useT();
  const language = useUiLanguage();
  const watchReason = position.watch_only_reason
    ? formatPositionWatchReason(position.watch_only_reason, language)
    : null;
  const rows = [
    { label: t("本次本金"), value: `${formatReportNumber(position.account_capital)} USDT` },
    { label: t("单笔风险"), value: `${position.risk_per_trade}%` },
    { label: t("最大亏损上限"), value: `${formatReportNumber(position.max_loss_amount)} USDT` },
  ];
  if (!watchReason) {
    if (position.entry_price_hint) {
      rows.push({ label: t("换算入场价"), value: formatReportNumber(position.entry_price_hint) });
    }
    if (position.stop_loss_hint) {
      rows.push({ label: t("换算止损价"), value: formatReportNumber(position.stop_loss_hint) });
    }
    rows.push({ label: t("建议数量"), value: position.suggested_size });
    rows.push({ label: t("建议名义仓位"), value: `${formatReportNumber(position.suggested_notional)} USDT` });
  }
  return (
    <div className="report-position-section" data-testid="report-position-section">
      <LevelRows rows={rows} />
      {watchReason ? <p className="report-plan-block__watch">{watchReason}</p> : null}
    </div>
  );
}
