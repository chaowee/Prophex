import { RefreshCcw, Wifi, WifiOff } from "lucide-react";
import { cn } from "@/ui/utils";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { MARKET_UNAVAILABLE_NOTICE } from "@/ui/lib/market-notices";
import { formatMarketDiagnosticDetail } from "@/ui/lib/market-diagnostics";
import { Button } from "@/ui/primitives/button/Button";

interface AnalysisOfflineCardProps {
  /** 诊断原文（`market_live` 那条检查的 detail）。只作为原因展示，不替代处置建议。 */
  cause?: string | null;
  /** 我方给的**可能性**（常见原因），接在诊断原文后面。不是网关的结论，所以措辞只能是"…时常见"。 */
  causeHint?: string | null;
  /** 处置建议。等待态没有结论时传 null，不写一句同义副句。 */
  detail?: string | null;
  isRetrying?: boolean;
  /** 没有可做的动作时不传（例如"还在确认行情源"）：那时不该出现一个点了没意义的按钮。 */
  onRetry?: () => void;
  /** 标题默认是故障声明；等待态传「正在确认行情源」，避免还没结论就先宣布不可用。 */
  title?: string;
  /** 等待态（kind="unknown"）：标题走 shimmer——它没有结论，不该长得像故障声明。 */
  pending?: boolean;
}

const COPY = {
  label: "行情连接状态",
  retry: "重试连接",
  retrying: "正在重试…",
};

export function AnalysisOfflineCard({
  cause = null,
  causeHint = null,
  detail = null,
  isRetrying = false,
  onRetry,
  title = MARKET_UNAVAILABLE_NOTICE.title,
  pending = false,
}: AnalysisOfflineCardProps) {
  const t = useT();
  const language = useUiLanguage();
  const causeText = cause ? formatMarketDiagnosticDetail(cause, language) : null;
  return (
    <section className="workspace-offline-panel" aria-label={t(COPY.label)} role="status" aria-live="polite">
      <div className="workspace-offline-panel__icon" aria-hidden="true">
        {pending ? <Wifi size={18} strokeWidth={2} /> : <WifiOff size={18} strokeWidth={2} />}
      </div>
      <div className="workspace-offline-panel__copy">
        <span className="workspace-offline-panel__eyebrow">{t(COPY.label)}</span>
        {/* 提醒卡标题：16px 档；等待态用 shimmer，结论态用实字。 */}
        <h2 className={cn("workspace-offline-panel__title type-title-lg", pending && "shimmer-text")}>{t(title)}</h2>
        {detail ? <p data-testid="market-unavailable-detail">{t(detail)}</p> : null}
        {/* 处置建议之外把证据也摆出来：没有这行，"数据源坏了"与"探测超时"看起来一模一样。
            逗号后面那句是**可能性**（见 `MARKET_SOURCE_CAUSE_HINT`），只有行情源那一档才有；
            用逗号而不是破折号是因为宽度：破折号是全角再加两侧空隙，会让这行在 375px 的栏里折成两行。 */}
        {causeText ? (
          <p className="workspace-offline-panel__cause" data-testid="market-unavailable-cause">
            {t("诊断：{cause}", { cause: causeText })}
            {causeHint ? t("，{hint}", { hint: t(causeHint) }) : null}
          </p>
        ) : null}
      </div>
      {/* onClick={undefined} 能通过类型检查，但会静默留下一个点了没反应的按钮，所以显式条件渲染。 */}
      {onRetry ? (
        <Button
          size="compact"
          onClick={onRetry}
          disabled={isRetrying}
          data-testid="retry-connection"
          leadingIcon={<RefreshCcw size={12} />}
        >
          {isRetrying ? <span className="shimmer-text">{t(COPY.retrying)}</span> : t(COPY.retry)}
        </Button>
      ) : null}
    </section>
  );
}
