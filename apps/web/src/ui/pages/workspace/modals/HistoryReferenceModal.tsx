import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { reportRowConclusionLabel, reportRowPlanLabel } from "../report-row-meta";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { REPORT_LIST_FAILED_TITLE } from "../workspace-labels";

interface HistoryReferenceModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  reports: ReportRecordResponse[];
  selectedReportId: string;
  onSelect: (reportId: string) => void;
  /** 报告列表的错误：有它就不是"没有可引用的报告"，而是"没查成"。 */
  reportsError?: ErrorFact | null;
  onRetryReports?: () => void;
  /** 这一份列表还没读回来：既不能说"没有"，也不能说"加载失败"。 */
  isLoadingReports?: boolean;
}

export function HistoryReferenceModal({
  open,
  onOpenChange,
  reports,
  selectedReportId,
  onSelect,
  reportsError = null,
  onRetryReports,
  isLoadingReports = false,
}: HistoryReferenceModalProps) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={t("本次参考的历史报告")}
      description={t("仅可引用当前交易对已完成或部分完成的报告。")}
      width="narrow"
      footer={
        // 点一行就立即生效，这个按钮不撤销任何选择——所以它是「关闭」而不是「取消」。
        <Button type="button" size="compact" onClick={() => onOpenChange(false)}>
          {t("关闭")}
        </Button>
      }
    >
      {reports.length > 0 ? (
        // 弹窗专用两列行：左时间戳（max-content），右结论（让出剩余宽度）。
        // 不再复用 360px 右栏的 report-rail__row——它在 620px 弹窗里会被拉成一条宽灰带。
        <ul className="history-reference__list" aria-label={t("可引用的历史报告")}>
          {reports.map((report) => {
            const isSelected = report.report_id === selectedReportId;
            const timeframe = report.summary?.primary_timeframe
              ? formatTimeframeLabel(report.summary.primary_timeframe, language)
              : null;
            const planLabel = reportRowPlanLabel(report, language);
            return (
              <li key={report.report_id} data-report-id={report.report_id}>
                <button
                  type="button"
                  aria-current={isSelected ? "true" : undefined}
                  className={isSelected ? "history-reference__row is-selected" : "history-reference__row"}
                  onClick={() => onSelect(report.report_id)}
                >
                  <span>
                    {timeframe
                      ? `${formatTimestampOrDash(report.updated_at)} · ${timeframe}`
                      : formatTimestampOrDash(report.updated_at)}
                  </span>
                  <span className="history-reference__summary">
                    <strong>{reportRowConclusionLabel(report, language)}</strong>
                    {planLabel ? <em className="history-reference__plan">{planLabel}</em> : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : reportsError ? (
        // 失败态优先于空态：列表没查成时说「暂无可引用」等于把请求失败说成"从来没有"，
        // 与报告栏同一个毛病（那边已经分开，这里原先漏了）。
        <div className="history-reference-error" role="alert">
          <strong>{t(REPORT_LIST_FAILED_TITLE)}</strong>
          <p>{formatErrorFact(reportsError)}</p>
          {onRetryReports ? (
            <Button size="dense" variant="quiet" onClick={onRetryReports}>
              {t("重试")}
            </Button>
          ) : null}
        </div>
      ) : isLoadingReports ? (
        // 读还没回来：这既不是一句"没有"，也不该是"失败"。与报告栏同一个毛病。
        <p className="history-reference-empty" role="status">
          {t("正在读取报告列表…")}
        </p>
      ) : (
        <p className="history-reference-empty">{t("当前交易对暂无可引用的历史报告。")}</p>
      )}
    </Modal>
  );
}
