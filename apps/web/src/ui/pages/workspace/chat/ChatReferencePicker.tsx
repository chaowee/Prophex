/**
 * 引用报告选择器：跨交易对列已载入的战术报告与战略研报，选中进引用 chips。
 * 列表来自工作区已载入的报告（不另开接口）；搜索框做本地过滤，支持外部点击与 Escape 关闭。
 */

import { useEffect, useRef, useState, type RefObject } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { reportRowConclusionLabel, reportRowPlanLabel } from "../report-row-meta";
import type { ChatReferenceCandidate } from "@/ui/domains/chat/chat-types";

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
  strategicLoadFailed = false,
  triggerRef,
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
  strategicLoadFailed?: boolean;
  triggerRef?: RefObject<HTMLButtonElement | null>;
  onToggleReference: (reportId: string) => void;
  onClose: () => void;
  onRetry: () => void;
  onLoadMore?: () => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const [filter, setFilter] = useState("");
  const pickerRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (isOpen) searchRef.current?.focus();
    else setFilter("");
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (pickerRef.current?.contains(target) || triggerRef?.current?.contains(target)) {
        return;
      }
      onClose();
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [isOpen, onClose, triggerRef]);

  const needle = filter.trim().toUpperCase();
  const visible = needle
    ? reports.filter((item) => {
        const isStrategic = item.kind === "strategic_research" || item.report_id.startsWith("res_");
        const tf = item.summary?.primary_timeframe
          ? formatTimeframeLabel(item.summary.primary_timeframe, language)
          : "";
        const conclusion = item.summary
          ? reportRowConclusionLabel(item as Pick<ReportRecordResponse, "summary" | "status">, language)
          : "";
        const plan = reportRowPlanLabel(item, language) ?? "";
        const strategicLabel = isStrategic ? `${t("战略研报")} ${item.symbol || t("全市场")} STRATEGIC MEMO` : "";
        return (
          item.symbol.toUpperCase().includes(needle) ||
          item.report_id.toUpperCase().includes(needle) ||
          (item.title ?? "").toUpperCase().includes(needle) ||
          strategicLabel.toUpperCase().includes(needle) ||
          tf.toUpperCase().includes(needle) ||
          conclusion.toUpperCase().includes(needle) ||
          plan.toUpperCase().includes(needle)
        );
      })
    : reports;
  const effectiveTotal = Math.max(total, reports.length);
  const showPagination = !isLoading && loadError === null && (hasMore || effectiveTotal > reports.length);

  return (
    <OverlayPresence open={isOpen}>
      {isOpen ? (
        <div
          ref={pickerRef}
          className="chat-reference-picker"
          id="chat-reference-picker"
          data-overlay-surface=""
          role="region"
          aria-label={t("引用报告")}
        >
          <div className="chat-reference-picker__head">
            <TextInput
              ref={searchRef}
              type="search"
              aria-label={t("搜索报告")}
              placeholder={t("搜索交易对、研报标题、周期或结论")}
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
          {!isLoading && loadError === null && strategicLoadFailed ? (
            <p className="chat-reference-picker__notice" role="status">
              {t("战略研报列表未能载入，当前仅显示战术报告。")}
            </p>
          ) : null}
          {!isLoading && loadError === null && visible.length === 0 ? (
            <p className="chat-reference-picker__empty">{t("没有匹配的报告")}</p>
          ) : null}
          {!isLoading && loadError === null && visible.length > 0 ? (
            <ul className="chat-reference-picker__list">
              {visible.map((report) => {
                const checked = pendingReferences.includes(report.report_id);
                const isStrategic = report.kind === "strategic_research" || report.report_id.startsWith("res_");
                const timeframe = report.summary?.primary_timeframe
                  ? formatTimeframeLabel(report.summary.primary_timeframe, language)
                  : null;
                const conclusion = report.summary
                  ? reportRowConclusionLabel(report as Pick<ReportRecordResponse, "summary" | "status">, language)
                  : report.status === "partial"
                    ? t("部分")
                    : t("完成");
                const plan = reportRowPlanLabel(report, language);
                const primaryText = isStrategic
                  ? report.title || (report.symbol ? report.symbol : t("全市场"))
                  : timeframe
                    ? `${report.symbol} · ${timeframe}`
                    : report.symbol;
                const kindLabel = isStrategic ? t("战略研报") : t("战术报告");
                const metaText = isStrategic
                  ? [report.symbol || t("全市场"), formatTimestampOrDash(report.updated_at)].filter(Boolean).join(" · ")
                  : [conclusion, plan, formatTimestampOrDash(report.updated_at)].filter(Boolean).join(" · ");
                return (
                  <li key={report.report_id} data-report-id={report.report_id}>
                    <label className="chat-reference-picker__row">
                      <input type="checkbox" checked={checked} onChange={() => onToggleReference(report.report_id)} />
                      <span className="chat-reference-picker__content">
                        <span className="chat-reference-picker__top">
                          <span className="chat-reference-picker__title">{primaryText}</span>
                          <span className="chat-reference-picker__kind">{kindLabel}</span>
                        </span>
                        {metaText ? <span className="chat-reference-picker__meta">{metaText}</span> : null}
                      </span>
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
      ) : null}
    </OverlayPresence>
  );
}
