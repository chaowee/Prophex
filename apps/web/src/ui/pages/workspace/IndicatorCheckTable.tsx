import { useT, tWarn } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { ScrollArea } from "@/ui/primitives/scroll-area";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { indicatorLabel } from "./indicator-labels";
import type { DebugIndicatorsResponse, DebugIndicatorEntry } from "@/generated/gateway-response-contracts";
import type { IndicatorCheckState } from "./use-indicator-check";

function formatValue(value: number | null): string {
  if (value === null) return "--";
  if (Math.abs(value) >= 1000) return value.toFixed(2);
  if (Math.abs(value) >= 1) return value.toFixed(4);
  if (Math.abs(value) >= 0.01) return value.toFixed(6);
  return value.toFixed(8);
}

function formatRange(entry: DebugIndicatorEntry): string {
  if (entry.min_value === null || entry.max_value === null) return "--";
  return `${formatValue(entry.min_value)} – ${formatValue(entry.max_value)}`;
}

/**
 * 核对表顶部的元信息摘要：计算口径、参与窗口根数、基准 K 线时刻与预热就绪状态。
 * 随行报出 `last_bar_ts`，使停更缓存与最新数据在界面上一眼可辨。
 */
function formatAuditMeta(data: DebugIndicatorsResponse): string {
  const t = (zh: string, params?: Record<string, string | number>) => tWarn(zh, params);
  const parts = [t("本地精算"), t("{count} 根 K 线", { count: data.candle_count })];
  const lastBar = data.last_bar_ts ? new Date(data.last_bar_ts) : null;
  if (lastBar && !Number.isNaN(lastBar.getTime())) {
    parts.push(t("截至 {time}", { time: formatTimestampOrDash(lastBar) }));
  }
  parts.push(data.warming_up_count > 0 ? t("{count} 项预热不足", { count: data.warming_up_count }) : t("全部就绪"));
  return parts.join(" · ");
}

function CheckTable({ data }: { data: DebugIndicatorsResponse }) {
  const t = useT();
  const indicatorKeys = Object.keys(data.indicators);

  return (
    <ScrollArea
      className="debug-panel__table-scroll"
      viewportClassName="debug-panel__table-viewport"
      contentClassName="debug-panel__table-content"
      ariaLabel={t("检查结果")}
    >
      <table className="debug-panel__table">
        <thead>
          <tr>
            <th>{t("指标")}</th>
            <th>{t("当前读数")}</th>
            <th>{t("前一根")}</th>
            <th>{t("窗口区间")}</th>
            <th>{t("有效样本")}</th>
          </tr>
        </thead>
        <tbody>
          {indicatorKeys.map((key) => {
            const entry = data.indicators[key];
            if (!entry) return null;
            const warmingUp = entry.status === "warming_up";
            return (
              <tr key={key} className={warmingUp ? "debug-panel__row--warn" : ""}>
                <td>
                  <span className="debug-panel__label">{t(indicatorLabel(key))}</span>
                </td>
                <td className="debug-panel__num">{formatValue(entry.value)}</td>
                <td className="debug-panel__num">{formatValue(entry.previous_value)}</td>
                <td className="debug-panel__num">{formatRange(entry)}</td>
                <td
                  className={`debug-panel__status ${warmingUp ? "debug-panel__status--warn" : ""}`}
                  data-testid="debug-sample-cell"
                >
                  {warmingUp
                    ? t("预热不足（需 {count} 根）", { count: entry.warmup_bars })
                    : t("{valid}/{total} 根", { valid: entry.valid_bars, total: data.candle_count })}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollArea>
  );
}

/**
 * 「技术输入 → 数据核对」面板内容（本地实时指标读数、窗口区间、有效样本与预热状态）。
 */
export function IndicatorCheckTable({ state, flush = false }: { state: IndicatorCheckState; flush?: boolean }) {
  const t = useT();
  const { data, isLoading, error, errorRetryable, retry } = state;
  const meta = data ? formatAuditMeta(data) : null;

  return (
    <div
      className={
        flush
          ? "debug-panel__body debug-panel__body--embedded debug-panel__body--flush"
          : "debug-panel__body debug-panel__body--embedded"
      }
    >
      {meta ? <p className="debug-panel__meta">{meta}</p> : null}
      {isLoading ? (
        <p className="debug-panel__loading" role="status">
          {t("加载中…")}
        </p>
      ) : (
        <>
          {error ? (
            <div className="debug-panel__error" role="alert">
              <p>{error}</p>
              {errorRetryable ? (
                <Button data-testid="indicator-check-retry" size="compact" variant="quiet" onClick={retry}>
                  {t("重试")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {data ? <CheckTable data={data} /> : null}
        </>
      )}
    </div>
  );
}
