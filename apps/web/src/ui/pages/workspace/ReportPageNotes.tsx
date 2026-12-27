import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDataQualityLabel } from "@/ui/lib/presentation";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatMissingSourceLabel } from "./report-structure-labels";

export type ReportReferenceNote = "updated" | "deleted" | "unreadable" | null;

export function ReportDataGapNote({ dataQuality }: { dataQuality: ReportRecordResponse["data_quality"] }) {
  const t = useT();
  const language = useUiLanguage();
  if (!dataQuality || dataQuality.status === "complete") return null;
  return (
    <p className="report-page__gap">
      {dataQuality.missing_sources.length
        ? t("缺少：{list}", {
            list: joinList(
              language,
              dataQuality.missing_sources.map((src) => formatMissingSourceLabel(src, language)),
            ),
          })
        : formatDataQualityLabel(dataQuality.status, language)}
    </p>
  );
}

export function ReportHistoryNote({
  reference,
  referenceNote,
  onOpenReport,
}: {
  reference: ReportRecordResponse["reference"];
  referenceNote: ReportReferenceNote;
  onOpenReport: (reportId: string) => void;
}) {
  const t = useT();
  if (!reference) return null;
  return (
    <p className="report-rail__reference">
      {referenceNote === "deleted" ? (
        <span className="report-rail__reference-text">{t("被引用报告")}</span>
      ) : (
        <button
          className="report-rail__reference-link"
          onClick={() => onOpenReport(reference.report_id ?? "")}
          type="button"
        >
          {t("查看被引用报告")}
        </button>
      )}
      {referenceNote === "updated" ? <span className="report-rail__reference-note">{t("（此后已更新）")}</span> : null}
      {referenceNote === "deleted" ? <span className="report-rail__reference-note">{t("（已被删除）")}</span> : null}
      {referenceNote === "unreadable" ? (
        <span className="report-rail__reference-note">{t("（它现在的状态这次没读到）")}</span>
      ) : null}
    </p>
  );
}
