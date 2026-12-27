import type { ReactNode } from "react";
import { ChartCandlestick, FileText, Search } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel, formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { reportRowConclusionLabel } from "./report-row-meta";
import { WorkspaceEmptyBody } from "./WorkspaceEmptyBody";

interface WorkspaceOfflineCenterProps {
  /** 顶部状态条内容：由调用方按 `market-source-state` 构造，本组件不重新判断原因。 */
  statusCard: ReactNode;
  symbol: string;
  timeframe: string;
  reports: ReportRecordResponse[];
  onOpenReport: (reportId: string) => void;
  /** 聚焦左栏搜索框；没有句柄就不渲染会点空的按钮。 */
  onFocusSymbolSearch?: () => void;
}

/**
 * 离线中栏：顶部状态条 + 卡内空态。
 *
 * 状态条说“发生了什么”，body 说“这块区域是什么、现在能做什么”；最近报告来自已载入的
 * 真实列表，不额外请求。正常图表态不经过这里。
 */
export function WorkspaceOfflineCenter({
  statusCard,
  symbol,
  timeframe,
  reports,
  onOpenReport,
  onFocusSymbolSearch,
}: WorkspaceOfflineCenterProps) {
  const t = useT();
  const language = useUiLanguage();
  const latestReport = reports[0] ?? null;
  const latestReportMeta = latestReport
    ? t("最近报告：{summary} · {time}", {
        summary: reportRowConclusionLabel(latestReport, language),
        time: formatTimestampOrDash(latestReport.updated_at),
      })
    : null;

  return (
    <section
      className="workspace-canvas workspace-canvas--empty workspace-canvas--with-status"
      aria-label={t("主观交易画布（图表）")}
    >
      <div className="workspace-canvas__status-bar">{statusCard}</div>
      <div className="workspace-canvas__body">
        <WorkspaceEmptyBody
          icon={<ChartCandlestick size={22} strokeWidth={1.8} />}
          context={`${symbol} · ${formatTimeframeLabel(timeframe, language)}`}
          title={t("行情恢复后会在这里显示 K 线")}
          detail={
            latestReport
              ? t("等待期间可以先看最近一份报告，或切换到其他交易对。")
              : t("等待期间也可以切换到其他交易对。")
          }
          meta={latestReportMeta}
          actions={
            latestReport || onFocusSymbolSearch ? (
              <>
                {latestReport ? (
                  <Button
                    variant="quiet"
                    size="dense"
                    leadingIcon={<FileText size={13} />}
                    onClick={() => onOpenReport(latestReport.report_id)}
                  >
                    {t("打开最近报告")}
                  </Button>
                ) : null}
                {onFocusSymbolSearch ? (
                  <Button variant="quiet" size="dense" leadingIcon={<Search size={13} />} onClick={onFocusSymbolSearch}>
                    {t("切换交易对")}
                  </Button>
                ) : null}
              </>
            ) : null
          }
        />
      </div>
    </section>
  );
}
