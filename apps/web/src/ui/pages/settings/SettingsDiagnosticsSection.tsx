import { ChevronRight } from "lucide-react";

import { isDesktopHost, openDesktopDataDir } from "@/ui/lib/desktop-bridge";
import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatMarketDiagnosticDetail } from "@/ui/lib/market-diagnostics";
import { Button } from "@/ui/primitives/button/Button";
import {
  formatDiagnosticsCheckLabel,
  formatDiagnosticsStatusWord,
  formatTimestampOrDash as formatTimestamp,
} from "@/ui/lib/presentation";
import type { DiagnosticsSummaryResponse } from "./settings-client";
import { SettingsActionRow } from "./SettingsActionRow";

/** 诊断状态 → 状态胶囊的色调。未知状态退回 attention，不编一档新的。 */
const STATUS_TONE: Record<string, "connected" | "error" | "attention"> = {
  ok: "connected",
  fail: "error",
  attention: "attention",
};

function statusTone(status: string): "connected" | "error" | "attention" {
  return STATUS_TONE[status] ?? "attention";
}

/**
 * 「诊断与维护」那一节：当前诊断读数、逐项检查的折叠列表，以及日志/诊断包两行入口。
 *
 * 单独成文件是为了让这一节的状态分支（有诊断 / 读取失败 / 正在读取）不再叠在整页组件里；
 * DOM、类名与文案逐字未变。
 */
export function SettingsDiagnosticsSection({
  busyAction,
  diagnostics,
  diagnosticsError,
  exportDiagnostics,
  isRefreshingDiagnostics = false,
  openLogs,
  refreshDiagnostics,
}: {
  busyAction: string | null;
  diagnostics: DiagnosticsSummaryResponse | null;
  diagnosticsError: ErrorFact | null;
  exportDiagnostics: () => Promise<void>;
  isRefreshingDiagnostics?: boolean;
  openLogs: () => Promise<void>;
  refreshDiagnostics: (force?: boolean) => Promise<void>;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <section className="system-panel">
      <div className="system-panel__head">
        <div>
          <h3>{t("诊断与维护")}</h3>
        </div>
      </div>
      {/* 整个区块并入页面的行语言——两行 action-row（值与动作在右列），
          逐项列表是第二行的展开区，横跨整行；不再有统计卡形态。 */}
      <div className="settings-action-list settings-action-list--tools">
        {diagnostics ? (
          <>
            <div className="settings-action-row">
              <div className="settings-action-row__meta">
                <strong>{t("当前诊断")}</strong>
                <span>{formatTimestamp(diagnostics.updated_at)}</span>
                {diagnosticsError ? (
                  // 旧的结论可以继续挂着（它比空白有用），但不许冒充"这次刷新的结果"。
                  <span role="alert">{t("这次没刷新成功，显示的是上一次读到的诊断。")}</span>
                ) : null}
              </div>
              <div className="settings-diagnostics-status">
                <span className={`status-pill status-pill--${statusTone(diagnostics.overall_status)}`}>
                  {formatDiagnosticsStatusWord(diagnostics.overall_status)}
                </span>
                <Button
                  size="compact"
                  variant="quiet"
                  aria-busy={isRefreshingDiagnostics || undefined}
                  onClick={() => void refreshDiagnostics(true)}
                  disabled={busyAction !== null || isRefreshingDiagnostics}
                >
                  {isRefreshingDiagnostics ? t("刷新中…") : t("刷新诊断")}
                </Button>
              </div>
            </div>
            <details className="settings-diagnostics-list settings-collapse">
              <summary className="settings-action-row">
                <div className="settings-action-row__meta">
                  <strong>{t("检查项")}</strong>
                  <span>{t("覆盖运行时、模型、存储与行情数据源")}</span>
                </div>
                <div className="settings-diagnostics-list__toggle">
                  <strong>{diagnostics.checks.length}</strong>
                  {/* summary 一旦 flex/grid 就失去原生三角，指示符必须真实存在（AGENTS §6）；
                      标签随状态互换，收起动作是找得到的。 */}
                  <ChevronRight size={12} strokeWidth={2} aria-hidden className="settings-collapse__chevron" />
                  <span className="settings-collapse__label--closed">{t("展开逐项状态")}</span>
                  <span className="settings-collapse__label--open">{t("收起逐项状态")}</span>
                </div>
              </summary>
              <div className="settings-diagnostics-list__region">
                <ul>
                  {diagnostics.checks.map((check) => (
                    <li key={check.check_id}>
                      {/* 三项一行：DOM 顺序即视觉顺序，读屏也照这个念。
                          "名称+状态"一行、说明另起一行的两行排法，十项要占 619px，
                          而每行只用了不到一半的横向空间。 */}
                      <strong>{formatDiagnosticsCheckLabel(check.check_id)}</strong>
                      <em>
                        {check.check_id === "market_live"
                          ? (formatMarketDiagnosticDetail(check.detail, language) ?? t(check.detail))
                          : t(check.detail)}
                      </em>
                      <span className="settings-status-tag">
                        <span
                          aria-hidden="true"
                          className={`settings-status-dot settings-status-dot--${statusTone(check.status)}`}
                        />
                        <span>{formatDiagnosticsStatusWord(check.status)}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </details>
          </>
        ) : diagnosticsError ? (
          <div className="settings-action-row">
            <div className="settings-action-row__meta">
              <strong>{t("诊断失败")}</strong>
              <span>{formatErrorFact(diagnosticsError)}</span>
            </div>
            <Button
              size="compact"
              variant="quiet"
              aria-busy={isRefreshingDiagnostics || undefined}
              onClick={() => void refreshDiagnostics(true)}
              disabled={busyAction !== null || isRefreshingDiagnostics}
            >
              {isRefreshingDiagnostics ? t("刷新中…") : t("重试")}
            </Button>
          </div>
        ) : (
          <div className="settings-action-row">
            <div className="settings-action-row__meta">
              <strong>{t("诊断状态")}</strong>
              <span>{t("正在读取诊断摘要。")}</span>
            </div>
          </div>
        )}
        <SettingsActionRow
          action={
            <Button size="compact" variant="quiet" onClick={() => void openLogs()} disabled={busyAction !== null}>
              {busyAction === "logs" ? t("加载中…") : t("查看日志")}
            </Button>
          }
          title={t("应用日志")}
        />
        <SettingsActionRow
          action={
            <div className="settings-diagnostics-status">
              {isDesktopHost() ? (
                <Button size="compact" variant="quiet" onClick={() => openDesktopDataDir()}>
                  {t("打开数据目录")}
                </Button>
              ) : null}
              <Button
                size="compact"
                variant="quiet"
                onClick={() => void exportDiagnostics()}
                disabled={busyAction !== null}
              >
                {busyAction === "export" ? t("导出中…") : t("导出")}
              </Button>
            </div>
          }
          description={t("内容已脱敏。")}
          title={t("导出诊断包")}
        />
      </div>
    </section>
  );
}
