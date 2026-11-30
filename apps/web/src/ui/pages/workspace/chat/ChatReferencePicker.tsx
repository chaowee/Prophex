/**
 * 引用报告选择器：跨交易对列已载入的报告，选中进引用 chips。
 * 列表来自工作区已载入的报告（不另开接口）；搜索框做本地过滤。
 */

import { useEffect, useRef, useState } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import type { ReportRecordResponse } from "../report-client";
import { reportRowConclusionLabel, reportRowPlanLabel } from "../report-row-meta";
import type { ChatReferenceCandidate } from "./chat-client";

export function ChatReferencePicker({
  isOpen,
  isLoading,
  loadError,
  pendingReferences,
  reports,
  total = 0,
  hasMore = false,
  isLoadingMore = false,
  loadMoreError = null,
  onToggleReference,
  onClose,
  onRetry,
  onLoadMore,
}: {
  isOpen: boolean;
  isLoading: boolean;
  loadError: ErrorFact | null;
  pendingReferences: string[];
  reports: ChatReferenceCandidate[];
  total?: number;
  hasMore?: boolean;
  isLoadingMore?: boolean;
  loadMoreError?: ErrorFact | null;
  onToggleReference: (reportId: string) => void;
  onClose: () => void;
  onRetry: () => void;
  onLoadMore?: () => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const [filter, setFilter] = useState("");
  const searchRef = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    if (isOpen) searchRef.current?.focus();
    else setFilter("");
  }, [isOpen]);
  if (!isOpen) {
    return null;
  }
  const needle = filter.trim().toUpperCase();
  const visible = needle
    ? reports.filter((item) => {
        const tf = item.summary?.primary_timeframe
          ? formatTimeframeLabel(item.summary.primary_timeframe, language)
          : "";
        const conclusion = item.summary
          ? reportRowConclusionLabel(item as Pick<ReportRecordResponse, "summary" | "status">, language)
          : "";
        const plan = reportRowPlanLabel(item, language) ?? "";
        return (
          item.symbol.toUpperCase().includes(needle) ||
          item.report_id.toUpperCase().includes(needle) ||
          tf.toUpperCase().includes(needle) ||
          conclusion.toUpperCase().includes(needle) ||
          plan.toUpperCase().includes(needle)
        );
      })
    : reports;
  const effectiveTotal = Math.max(total, reports.length);
  const showPagination = !isLoading && loadError === null && (hasMore || effectiveTotal > reports.length);
  return (
    <div className="chat-reference-picker" id="chat-reference-picker" role="region" aria-label={t("引用报告")}>
      <div className="chat-reference-picker__head">
        <TextInput
          ref={searchRef}
          type="search"
          aria-label={t("搜索报告")}
          placeholder={t("搜索交易对、周期或结论")}
          size="dense"
          value={filter}
          onChange={(event) => setFilter(event.target.value)}
        />
        <Button variant="quiet" size="dense" onClick={onClose}>
          {t("关闭")}
        </Button>
      </div>
      {isLoading ? <p className="chat-reference-picker__empty">{t("正在载入报告……")}</p> : null}
      {loadError !== null ? (
        <div className="chat-reference-picker__error" role="alert">
          <span>{formatErrorFact(loadError)}</span>
          <Button variant="quiet" size="dense" onClick={onRetry}>
            {t("重试")}
          </Button>
        </div>
      ) : null}
      {!isLoading && loadError === null && visible.length === 0 ? (
        <p className="chat-reference-picker__empty">{t("没有匹配的报告")}</p>
      ) : null}
      {!isLoading && loadError === null && visible.length > 0 ? (
        <ul className="chat-reference-picker__list">
          {visible.map((report) => {
            const checked = pendingReferences.includes(report.report_id);
            const timeframe = report.summary?.primary_timeframe
              ? formatTimeframeLabel(report.summary.primary_timeframe, language)
              : null;
            const conclusion = report.summary
              ? reportRowConclusionLabel(report as Pick<ReportRecordResponse, "summary" | "status">, language)
              : report.status === "partial"
                ? t("部分")
                : t("完成");
            const plan = reportRowPlanLabel(report, language);
            const metaText = [conclusion, plan, formatTimestampOrDash(report.updated_at)].filter(Boolean).join(" · ");
            return (
              <li key={report.report_id} data-report-id={report.report_id}>
                <label className="chat-reference-picker__row">
                  <input type="checkbox" checked={checked} onChange={() => onToggleReference(report.report_id)} />
                  <span>{timeframe ? `${report.symbol} · ${timeframe}` : report.symbol}</span>
                  <span className="chat-reference-picker__meta">{metaText}</span>
                </label>
              </li>
            );
          })}
        </ul>
      ) : null}
      {showPagination ? (
        <div className="chat-reference-picker__foot">
          <span className="chat-reference-picker__meta">
            {t("已载入 {loaded} 份（共 {total} 份）", { loaded: reports.length, total: effectiveTotal })}
          </span>
          {hasMore && onLoadMore ? (
            <Button variant="quiet" size="dense" disabled={isLoadingMore} onClick={onLoadMore}>
              {isLoadingMore ? t("读取中…") : t("加载更早的")}
            </Button>
          ) : null}
          {loadMoreError !== null ? (
            <span className="chat-reference-picker__error" role="alert">
              {formatErrorFact(loadMoreError)}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
