import { useRef } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { InlineConfirm } from "@/ui/primitives/confirm";

import type { MarketStorageReportResponse } from "@/ui/domains/settings/market-data-client";
import { formatBytes } from "./market-data-format";

interface MarketDataStorageSectionProps {
  report: MarketStorageReportResponse | null;
  loading: boolean;
  error: ErrorFact | null;
  confirmingSymbol: string | null;
  deletingSymbol: string | null;
  deleteError: ErrorFact | null;
  onReload: () => void;
  onAskDelete: (symbol: string) => void;
  onCancelDelete: () => void;
  onConfirmDelete: () => void;
}

/**
 * 「存储」区：行情库总占用、磁盘剩余、低空间提醒与逐库清理。
 *
 * 三条来自网关的读数纪律在这里只是如实显示：
 * - `free_bytes = null` 说「无法读取」，不说「剩余 0」；
 * - `low_space = null` 不出提醒（不知道就不下结论），`true` 才出，且只提醒**不拦截**下载；
 * - `in_watchlist = false` 是「不在自选」，不是「无效」——孤儿库照样可清。
 *
 * 删除是不可撤销操作：入口用 danger-ghost，二次确认在行内完成；删除在飞时按钮禁用，
 * 失败时确认态保留，错误原话显示在列表上方。
 */
export function MarketDataStorageSection({
  report,
  loading,
  error,
  confirmingSymbol,
  deletingSymbol,
  deleteError,
  onReload,
  onAskDelete,
  onCancelDelete,
  onConfirmDelete,
}: MarketDataStorageSectionProps) {
  const t = useT();
  const deleteButtonRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const free = report?.free_bytes ?? null;

  const cancelDelete = (symbol: string) => {
    onCancelDelete();
    requestAnimationFrame(() => deleteButtonRefs.current[symbol]?.focus());
  };

  return (
    <section className="grid gap-2">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="m-0 type-title-sm text-text-primary">{t("存储")}</h3>
        <Button disabled={loading} onClick={onReload} size="compact" variant="quiet">
          {loading ? t("刷新中…") : t("刷新")}
        </Button>
      </div>

      {error ? (
        <div className="settings-inspector-empty" role="alert">
          <strong>{report === null ? t("存储读取失败") : t("存储读取失败（下方是上一次读到的结果）")}</strong>
          <span>{formatErrorFact(error)}</span>
        </div>
      ) : null}

      {report === null && error === null ? (
        <div className="settings-inspector-empty">
          <strong>{t("正在读取行情库占用")}</strong>
          <span>{t("统计本机行情库文件与磁盘剩余空间。")}</span>
        </div>
      ) : null}

      {report !== null ? (
        <>
          <p className="m-0 type-body-xs text-text-secondary">
            {t("行情库共 {total} · 磁盘剩余 {free}", {
              total: formatBytes(report.total_bytes),
              free: free === null ? t("无法读取") : formatBytes(free),
            })}
          </p>
          {report.low_space === true ? (
            <div className="settings-feedback" role="status">
              <strong>{t("磁盘剩余低于 {threshold}", { threshold: formatBytes(report.threshold_bytes) })}</strong>
              <span>{t("下载仍可开始，但可能写满磁盘；可以先清理不再需要的行情库。")}</span>
            </div>
          ) : null}
          {deleteError ? (
            <div className="settings-feedback settings-feedback--error" role="alert">
              <strong>{t("删除失败")}</strong>
              <span>{formatErrorFact(deleteError)}</span>
            </div>
          ) : null}

          {report.stores.length === 0 ? (
            <div className="settings-inspector-empty">
              <strong>{t("本机还没有行情库文件")}</strong>
              <span>{t("查看或下载行情后，这里会列出每个交易对的占用。")}</span>
            </div>
          ) : (
            <div className="settings-inspector-panel">
              {report.stores.map((item) => {
                const confirming = confirmingSymbol === item.symbol;
                const busy = deletingSymbol === item.symbol;
                return (
                  <div className="settings-inspector-row settings-inspector-row--centered" key={item.symbol}>
                    <strong>{item.symbol}</strong>
                    <span className="grid gap-1">
                      <span className="flex flex-wrap items-center justify-between gap-2">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="settings-inspector-row__value">{formatBytes(item.bytes)}</span>
                          {item.in_watchlist ? null : (
                            <span className="status-pill status-pill--neutral">{t("不在自选")}</span>
                          )}
                        </span>
                        <Button
                          ref={(element) => {
                            deleteButtonRefs.current[item.symbol] = element;
                          }}
                          aria-controls={confirming ? `market-store-delete-${item.symbol}` : undefined}
                          aria-expanded={confirming || undefined}
                          disabled={deletingSymbol !== null || confirming}
                          onClick={() => onAskDelete(item.symbol)}
                          size="dense"
                          variant="danger-ghost"
                        >
                          {t("删除")}
                        </Button>
                      </span>
                    </span>
                    {confirming ? (
                      <InlineConfirm
                        busy={busy}
                        busyLabel={t("正在删除…")}
                        cancelLabel={t("取消")}
                        className="settings-inspector-row__confirm"
                        confirmLabel={t("确认删除")}
                        id={`market-store-delete-${item.symbol}`}
                        message={t("删除 {symbol} 的行情库？此操作不可撤销；若当前正在查看它，图表会从上游重新取数。", {
                          symbol: item.symbol,
                        })}
                        onCancel={() => cancelDelete(item.symbol)}
                        onConfirm={onConfirmDelete}
                      />
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
