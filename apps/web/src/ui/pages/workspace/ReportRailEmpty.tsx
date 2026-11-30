import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { REPORT_LIST_FAILED_TITLE } from "./workspace-labels";

type ReportRailEmptyMode = "error" | "loading" | "none";

interface ReportRailEmptyProps {
  mode: ReportRailEmptyMode;
  error: MessageFact | null;
  isLoading: boolean;
  onRetry?: () => void;
}

/** 右栏报告列表的三种空态：读失败、还在读、读回来确实为空。三者不同形。 */
export function ReportRailEmpty({ mode, error, isLoading, onRetry }: ReportRailEmptyProps) {
  const t = useT();
  if (mode === "error") {
    return (
      <section className="report-rail report-rail--empty" aria-live="polite" data-testid="report-rail-empty">
        <div>
          <h3>{t(REPORT_LIST_FAILED_TITLE)}</h3>
          <p data-testid="reports-error-detail">{error === null ? null : formatErrorFact(error)}</p>
          {onRetry ? (
            <Button
              aria-busy={isLoading || undefined}
              data-testid="retry-reports"
              disabled={isLoading}
              onClick={onRetry}
              size="dense"
              variant="quiet"
            >
              {isLoading ? t("重试中…") : t("重试")}
            </Button>
          ) : null}
        </div>
      </section>
    );
  }
  if (mode === "loading") {
    return (
      <section className="report-rail report-rail--empty" aria-live="polite" data-testid="report-rail-loading">
        <div>
          <h3>{t("正在读取报告列表…")}</h3>
        </div>
      </section>
    );
  }
  return (
    <section className="report-rail report-rail--empty" aria-live="polite" data-testid="report-rail-empty">
      <div>
        <h3>{t("暂无分析报告")}</h3>
        <p>{t("完成当前交易对的分析后，报告会保留在这里供后续查看和引用。")}</p>
      </div>
    </section>
  );
}
