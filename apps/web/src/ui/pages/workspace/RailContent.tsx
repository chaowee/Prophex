import { memo, useEffect, useRef, useState } from "react";
import { Trash2 } from "lucide-react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { ReportDeleteDialog } from "./report-delete-dialog";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { ReportRailEmpty } from "./ReportRailEmpty";
import { reportRowConclusionLabel, reportRowPlanLabel } from "./report-row-meta";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { useFlip } from "@/ui/lib/use-flip";
import { Button } from "@/ui/primitives/button/Button";
import { IconButton } from "@/ui/primitives/icon-button";

/**
 * 右栏「报告」页签：**只列这个交易对的报告**。
 *
 * 正文（结论／评估／缺口／市场背景／信号流／角色分歧）搬进了整页 `ReportPageView`——在 326px 的
 * 栏里它必然折成一堵墙。点一行就是"打开整页"；这里保留的是**管理面**：选中态、删除、"新"徽标、
 * 读失败/空/加载三态。
 *
 * 右栏不渲染「关联图层」块：它与「画布建议」是同一份数据的第二次渲染，还带着另一套
 * 措辞（"已接受"）；"从右栏定位画布图层"也不做（用户裁定），已保留的线段在画布上
 * 直接点选即可。
 *
 * 类名族是 `report-rail__*`：正文块的样式也复用这些类名。
 */

interface ReportRailContentProps {
  reports: ReportRecordResponse[];
  selectedReportId: string;
  onSelectReport: (reportId: string) => void;
  onDeleteReport?: (reportId: string) => Promise<string | null>;
  detailError?: ErrorFact | null;
  isLoadingDetail?: boolean;
  onRetryDetail?: () => void;
  reportsError?: ErrorFact | null;
  onRetryReports?: () => void;
  /** 这个交易对的报告列表是否已经读回来（首帧读取还在飞时为 false）。 */
  isLoadingReports?: boolean;
  /** 网关给的真总数（与列表同源：只数解得出来的行）；缺省时按已载入数说。 */
  reportsTotal?: number;
  hasMoreReports?: boolean;
  isLoadingMoreReports?: boolean;
  onLoadMoreReports?: () => void;
  /** 「加载更早的」这次没读到：它与"列表读不到"是两件事，各有各的位置。 */
  loadMoreReportsError?: ErrorFact | null;
  /** 进整页读这份报告：点行**只**选中，进页由行尾那个「打开」负责。 */
  onOpenReport?: (reportId: string) => void;
}

/** memo：报告列只在列表/选中/读取状态变化时变，报价 tick 不必重排这一列。 */
export const ReportRailContent = memo(function ReportRailContent({
  reports,
  selectedReportId,
  onSelectReport,
  onDeleteReport,
  detailError = null,
  isLoadingDetail = false,
  onRetryDetail,
  reportsError = null,
  onRetryReports,
  isLoadingReports = false,
  reportsTotal,
  hasMoreReports = false,
  isLoadingMoreReports = false,
  onLoadMoreReports,
  loadMoreReportsError = null,
  onOpenReport,
}: ReportRailContentProps) {
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const deleteButtonRef = useRef<HTMLButtonElement | null>(null);
  // 条里的顺序由网关按 `updated_at DESC` 给（最新在最前），所以"最新"就是 reports[0]。
  // 这里只让"刚到的"这件事看得见：首个报告之后才出现的那个 id 打上「新」，点过它才消失——
  // 自动选中不算"看过"，那不是用户的动作。
  const [freshBySymbol, setFreshBySymbol] = useState<Record<string, string | null>>({});
  const t = useT();
  const language = useUiLanguage();
  const knownNewestBySymbolRef = useRef(new Map<string, string | null>());
  const currentSymbol = reports[0]?.symbol ?? "";
  const freshReportId = currentSymbol ? (freshBySymbol[currentSymbol] ?? null) : null;
  useEffect(() => {
    const symbolKey = reports[0]?.symbol;
    if (!symbolKey) return;
    const newestId = reports[0]?.report_id ?? null;
    const hasSeenSymbol = knownNewestBySymbolRef.current.has(symbolKey);
    const previousId = knownNewestBySymbolRef.current.get(symbolKey) ?? null;
    knownNewestBySymbolRef.current.set(symbolKey, newestId);
    if (hasSeenSymbol && newestId && previousId && previousId !== newestId) {
      setFreshBySymbol((current) => ({ ...current, [symbolKey]: newestId }));
    }
  }, [reports]);
  // 列表换位：新报告插到最前时，既有行以换位弹簧下滑让位、新行从 blur 现形；
  // 删行/加载更早同理。身份跨渲染稳定，轮询刷新的同一批行不会重播。
  const reportListRef = useRef<HTMLUListElement | null>(null);
  useFlip(
    reportListRef,
    reports.map((item) => item.report_id).join(","),
    ".report-rail__list-item",
    (node) => node.dataset.reportId ?? "",
    // 换标的 = 换了一份报告列表：旧基准不能跨上下文沿用。
    reports[0]?.symbol ?? "",
  );
  if (reports.length === 0) {
    // 拉取失败、还在读、读回来确实为空：三者不同形，顺序固定（失败先于加载）。
    const mode = reportsError ? "error" : isLoadingReports ? "loading" : "none";
    return <ReportRailEmpty mode={mode} error={reportsError} isLoading={isLoadingReports} onRetry={onRetryReports} />;
  }

  const pendingReport =
    pendingDeleteId === null ? null : (reports.find((report) => report.report_id === pendingDeleteId) ?? null);

  return (
    <section className="report-rail">
      <div className="report-rail__head">
        <h3>{t("{symbol} 报告", { symbol: reports[0]?.symbol ?? "" }, "rail.reports")}</h3>
        {/* 真总数与已载入数分开说：拿已载入数冒充总数，是"还更多"这件事被吞掉的地方。 */}
        <span className="report-rail__count">
          {reportsTotal !== undefined && reportsTotal > reports.length
            ? t("已载入 {loaded} 份（共 {total} 份）", { loaded: reports.length, total: reportsTotal })
            : t("{count} 份", { count: reports.length })}
        </span>
      </div>
      <ul ref={reportListRef} className="report-rail__list" aria-label={t("历史分析报告")}>
        {reports.map((item) => {
          const isSelected = item.report_id === selectedReportId;
          const updatedAtLabel = formatTimestampOrDash(item.updated_at);
          const timeframeLabel = item.summary?.primary_timeframe
            ? formatTimeframeLabel(item.summary.primary_timeframe, language)
            : null;
          const planLabel = reportRowPlanLabel(item, language);
          const deleteLabel =
            updatedAtLabel === "--" ? t("删除报告") : t("删除 {time} 的报告", { time: updatedAtLabel });
          const referenced = item.reference_report_id
            ? reports.find((candidate) => candidate.report_id === item.reference_report_id)
            : undefined;
          const directionTone =
            item.summary?.direction === "long" ? "long" : item.summary?.direction === "short" ? "short" : "neutral";
          return (
            <li
              key={item.report_id}
              className={isSelected ? "report-rail__list-item is-selected" : "report-rail__list-item"}
              data-report-id={item.report_id}
            >
              <button
                type="button"
                aria-current={isSelected ? "true" : undefined}
                className={isSelected ? "report-rail__row is-selected" : "report-rail__row"}
                onClick={() => {
                  if (item.report_id === freshReportId && currentSymbol) {
                    setFreshBySymbol((current) => ({ ...current, [currentSymbol]: null }));
                  }
                  onSelectReport(item.report_id);
                }}
              >
                <span>
                  {timeframeLabel ? `${updatedAtLabel} · ${timeframeLabel}` : updatedAtLabel}
                  {item.report_id === freshReportId ? (
                    <span className="report-rail__fresh" title={t("本次会话内新到达的报告")}>
                      {t("新")}
                    </span>
                  ) : null}
                </span>
                <strong>
                  <span aria-hidden="true" className={`report-rail__dot report-rail__dot--${directionTone}`} />
                  <span>{reportRowConclusionLabel(item, language)}</span>
                </strong>
                {planLabel ? (
                  <span className="report-rail__list-reference" data-testid="report-row-plan">
                    {planLabel}
                  </span>
                ) : null}
                {/* "引自谁"：被引用那份也在列表里时给它的时间，否则只说"更早的一份"——
                    查不到不等于它不存在，所以不编时间、也不显示 id（机器身份不占正文，②）。 */}
                {item.reference_report_id ? (
                  <span className="report-rail__list-reference">
                    {t("引自 {source}", {
                      source: referenced ? formatTimestampOrDash(referenced.updated_at) : t("更早的一份"),
                    })}
                  </span>
                ) : null}
              </button>
              {onOpenReport || onDeleteReport ? (
                <div className="report-rail__row-actions">
                  {onOpenReport ? (
                    <Button
                      className="report-rail__open"
                      onClick={() => {
                        onSelectReport(item.report_id);
                        onOpenReport(item.report_id);
                      }}
                      size="dense"
                      variant="quiet"
                    >
                      {t("打开")}
                    </Button>
                  ) : null}
                  {onDeleteReport ? (
                    <IconButton
                      className="report-rail__delete"
                      icon={<Trash2 size={13} strokeWidth={1.8} />}
                      label={deleteLabel}
                      onClick={(event) => {
                        deleteButtonRef.current = event.currentTarget;
                        setPendingDeleteId(item.report_id);
                      }}
                      size="chip"
                      variant="subtle"
                    />
                  ) : null}
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
      {hasMoreReports && onLoadMoreReports ? (
        <Button
          aria-busy={isLoadingMoreReports || undefined}
          className="report-rail__more"
          data-testid="load-more-reports"
          disabled={isLoadingMoreReports}
          onClick={onLoadMoreReports}
          size="dense"
          variant="quiet"
        >
          {isLoadingMoreReports ? t("读取中…") : t("加载更早的")}
        </Button>
      ) : null}
      {loadMoreReportsError ? (
        <p className="report-rail__delete-error" role="alert">
          {formatErrorFact(loadMoreReportsError)}
        </p>
      ) : null}
      {detailError ? (
        <section className="report-rail__detail-error" role="alert">
          <p>{formatErrorFact(detailError)}</p>
          {onRetryDetail ? (
            <Button
              size="dense"
              variant="quiet"
              disabled={isLoadingDetail}
              aria-busy={isLoadingDetail || undefined}
              onClick={onRetryDetail}
            >
              {isLoadingDetail ? t("重试中…") : t("重试")}
            </Button>
          ) : null}
        </section>
      ) : null}
      <ReportDeleteDialog
        onAfterClose={() => {
          if (document.activeElement !== document.body) return;
          reportListRef.current?.querySelector<HTMLButtonElement>(".report-rail__row")?.focus();
        }}
        onClose={() => setPendingDeleteId(null)}
        onDelete={(id) => Promise.resolve(onDeleteReport?.(id) ?? null)}
        report={pendingReport}
        returnFocusRef={deleteButtonRef}
      />
    </section>
  );
});
