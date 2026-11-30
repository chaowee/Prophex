import type { OutputLanguage } from "@/generated/gateway-contracts";
import { translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";

import { LevelRows } from "./report-level-rows";
import type { ReportPositionResult } from "./report-client";
import { formatReportNumber } from "./report-numbers";
import { formatWatchReason } from "./report-quality-labels";

const POSITION_WATCH_REASON_LABELS: Record<string, string> = {
  "no directional bias": "本次结论无方向偏向，不生成建议仓位。",
  "stop/target on the wrong side of entry": "止损或目标位于入场价错误一侧，不生成建议仓位。",
  "position size rounds down to zero": "按风险上限折算的数量不足最小精度，不生成建议仓位。",
};

function formatPositionWatchReason(reason: string, language: OutputLanguage): string {
  const mapped = POSITION_WATCH_REASON_LABELS[reason];
  if (mapped) return translate(mapped, language);
  return formatWatchReason(reason, language);
}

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
