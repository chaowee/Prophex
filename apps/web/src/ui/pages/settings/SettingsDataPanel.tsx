import { useEffect, useRef, useState, type ReactNode } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, zhKey } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";
import { SettingsActionRow } from "./SettingsActionRow";
import type { DiagnosticsSummaryResponse, RuntimeStatusResponse } from "@/ui/domains/settings/settings-client";
import { INSPECTORS, type InspectorContent } from "./settings-page-utils";

type CopyState = "idle" | "copied" | "failed";

type Props = {
  diagnostics?: DiagnosticsSummaryResponse | null;
  diagnosticsError?: ErrorFact | null;
  openMarketData: () => void;
  refreshDataStatus?: () => void;
  runtimeStatus?: RuntimeStatusResponse | null;
  runtimeStatusError?: ErrorFact | null;
  runtimeStatusLoading?: boolean;
  setInspector: (content: InspectorContent | null) => void;
};

/** 设置页「数据」：行情数据、状态目录路径、业务库完整性与本地数据的去向。只读 + 立即动作，没有草稿。 */
export function SettingsDataPanel({
  diagnostics = null,
  diagnosticsError = null,
  openMarketData,
  refreshDataStatus,
  runtimeStatus = null,
  runtimeStatusError = null,
  runtimeStatusLoading = false,
  setInspector,
}: Props) {
  const t = useT();
  const [copyState, setCopyState] = useState<CopyState>("idle");
  const copyTimerRef = useRef<number | null>(null);
  const stateDir = runtimeStatus?.state_dir ?? null;
  const databaseCheck = diagnostics?.checks.find((check) => check.check_id === "database_storage") ?? null;

  useEffect(
    () => () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    },
    [],
  );

  async function copyStateDir() {
    if (!stateDir) return;
    try {
      await navigator.clipboard.writeText(stateDir);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    copyTimerRef.current = window.setTimeout(() => setCopyState("idle"), 2000);
  }

  const stateDirDescription: ReactNode = stateDir ? (
    <>
      {stateDir} · {t("停机后复制该目录即可完整备份业务库、行情库、设置与日志。")}
    </>
  ) : runtimeStatusLoading ? (
    zhKey("正在读取状态目录路径…")
  ) : runtimeStatusError ? (
    <>{t("这次没读到状态目录路径：{detail}", { detail: formatErrorFact(runtimeStatusError) })}</>
  ) : (
    zhKey("正在读取状态目录路径…")
  );

  const integrityStatusText = databaseCheck
    ? databaseCheck.status === "ok"
      ? t("正常")
      : t("异常")
    : diagnosticsError
      ? t("无法读取")
      : t("检测中…");

  const integrityDescription: ReactNode | undefined = databaseCheck ? (
    databaseCheck.status === "ok" ? (
      zhKey("本机 SQLite 业务库读写与完整性自检通过。")
    ) : (
      <>{databaseCheck.detail}</>
    )
  ) : diagnosticsError ? (
    <>{formatErrorFact(diagnosticsError)}</>
  ) : undefined;

  return (
    <div className="system-tools-page">
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("行情数据")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <SettingsActionRow action={<span className="type-data-md">Binance</span>} title={zhKey("数据源")} />
          <SettingsActionRow
            action={
              <Button size="compact" variant="quiet" onClick={openMarketData}>
                {t("检查与下载")}
              </Button>
            }
            description={zhKey("覆盖缺口与库占用。")}
            title={zhKey("覆盖检查与下载")}
          />
        </div>
      </section>
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("数据与隐私")}</h3>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <SettingsActionRow
            action={<span className="type-data-md">{t("本机 SQLite")}</span>}
            title={zhKey("数据存放")}
          />
          <SettingsActionRow
            action={
              stateDir ? (
                <Button size="compact" variant="quiet" onClick={() => void copyStateDir()}>
                  {copyState === "copied" ? t("已复制") : copyState === "failed" ? t("复制失败") : t("复制路径")}
                </Button>
              ) : runtimeStatusError && refreshDataStatus ? (
                <Button size="compact" variant="quiet" onClick={refreshDataStatus}>
                  {t("重试")}
                </Button>
              ) : null
            }
            description={stateDirDescription}
            title={zhKey("本机状态目录")}
          />
          <SettingsActionRow
            action={
              diagnosticsError && !databaseCheck && refreshDataStatus ? (
                <Button size="compact" variant="quiet" onClick={refreshDataStatus}>
                  {t("重试")}
                </Button>
              ) : (
                <span className="type-data-md">{integrityStatusText}</span>
              )
            }
            description={integrityDescription}
            title={zhKey("业务库完整性")}
          />
          <SettingsActionRow
            action={
              <Button size="compact" variant="quiet" onClick={() => setInspector(INSPECTORS.key)}>
                {t("查看说明")}
              </Button>
            }
            title={zhKey("密钥存储")}
          />
          <SettingsActionRow
            action={
              <Button size="compact" variant="quiet" onClick={() => setInspector(INSPECTORS.data)}>
                {t("查看说明")}
              </Button>
            }
            title={zhKey("发送给模型的内容")}
          />
        </div>
      </section>
    </div>
  );
}
