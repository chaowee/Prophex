import { useState, type RefObject } from "react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatReportStatusLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { ConfirmDialog } from "@/ui/primitives/confirm";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

type Props = {
  /** 待删的那一份；`null` = 框关着。 */
  report: ReportRecordResponse | null;
  onClose: () => void;
  /** 返回 `null` = 删成了；返回一句 = 失败原因（控制器已经算好）。抛异常同样保持打开。 */
  onDelete: (reportId: string) => Promise<string | null>;
  returnFocusRef?: RefObject<HTMLElement | null>;
  onAfterClose?: () => void;
};

/**
 * 删除报告的确认框。
 *
 * 报告建议不落图，所以删除没有"图层怎么处置"那一问。确认框只负责结构：
 * 失败由控制器 toast 说明，框保持打开；删除在飞时 Escape/遮罩/关闭键都不可用。
 */
export function ReportDeleteDialog({ report, onClose, onDelete, returnFocusRef, onAfterClose }: Props) {
  const t = useT();
  const language = useUiLanguage();
  const [deleting, setDeleting] = useState(false);

  const runDelete = () => {
    if (!report || deleting) return;
    setDeleting(true);
    void onDelete(report.report_id)
      .then((message) => {
        setDeleting(false);
        if (message === null || message === undefined) onClose();
      })
      .catch(() => {
        // 控制器负责把错误说给用户；这里只保证"异常"不被当成"删成了"。
        setDeleting(false);
      });
  };

  return (
    <ConfirmDialog
      busy={deleting}
      busyLabel={t("正在删除…")}
      cancelLabel={t("取消")}
      confirmLabel={t("确认删除")}
      description={t("此操作不可撤销。")}
      details={
        report
          ? [
              { label: t("标的"), value: report.symbol },
              { label: t("时间"), value: formatTimestampOrDash(report.updated_at) },
              { label: t("状态"), value: formatReportStatusLabel(report.status, language) },
            ]
          : []
      }
      onAfterClose={onAfterClose}
      onClose={onClose}
      onConfirm={runDelete}
      open={report !== null}
      returnFocusRef={returnFocusRef}
      title={t("删除报告")}
    />
  );
}
