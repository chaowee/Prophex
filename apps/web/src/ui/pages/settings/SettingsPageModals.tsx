import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { Button } from "@/ui/primitives/button/Button";
import { ConfirmDialog } from "@/ui/primitives/confirm";
import { Modal } from "@/ui/primitives/modal/Modal";
import { MarketDataModal } from "./MarketDataModal";
import { InspectorRow } from "./InspectorRow";
import type { SystemLogEntryResponse } from "./settings-client";
import { formatTimestampOrDash as formatTimestamp } from "@/ui/lib/presentation";
import { type InspectorContent, type InspectorDetail, type languageCopy } from "./settings-page-utils";

function InspectorDetailSection({ detail }: { detail: InspectorDetail }) {
  const t = useT();
  const language = useUiLanguage();
  const [text, setText] = useState<string | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    let disposed = false;
    setLoadFailed(false);
    void detail
      .loadText(language)
      .then((loaded) => {
        if (!disposed) setText(loaded);
      })
      .catch((error: unknown) => {
        if (!disposed) setLoadFailed(true);
        logger.warn("load inspector detail failed", { label: detail.label, error: String(error) });
      });
    return () => {
      disposed = true;
    };
  }, [detail, language]);

  return (
    <details className="settings-inspector-panel settings-inspector-legal">
      <summary>{t(detail.label)}</summary>
      <pre>{loadFailed ? t("这次没读到许可全文。") : (text ?? t("正在读取许可全文…"))}</pre>
    </details>
  );
}

export type ConfirmationAction = "clear-key" | "reset-settings";

interface SettingsPageModalsProps {
  busyAction: string | null;
  confirmation: ConfirmationAction | null;
  copy: ReturnType<typeof languageCopy>;
  inspector: InspectorContent | null;
  marketDataOpen: boolean;
  onConfirm: (action: ConfirmationAction) => void;
  rulesOpen: boolean;
  setConfirmation: Dispatch<SetStateAction<ConfirmationAction | null>>;
  setInspector: Dispatch<SetStateAction<InspectorContent | null>>;
  setMarketDataOpen: Dispatch<SetStateAction<boolean>>;
  setRulesOpen: Dispatch<SetStateAction<boolean>>;
  systemLogs: SystemLogEntryResponse[] | null;
}

export function SettingsPageModals({
  busyAction,
  confirmation,
  copy,
  inspector,
  marketDataOpen,
  onConfirm,
  rulesOpen,
  setConfirmation,
  setInspector,
  setMarketDataOpen,
  setRulesOpen,
  systemLogs,
}: SettingsPageModalsProps) {
  const t = useT();
  return (
    <>
      <MarketDataModal open={marketDataOpen} onOpenChange={setMarketDataOpen} />
      <Modal
        open={rulesOpen}
        onOpenChange={setRulesOpen}
        title={copy.mechanismTitle}
        footer={
          <Button size="compact" onClick={() => setRulesOpen(false)}>
            {t("关闭")}
          </Button>
        }
      >
        <p className="m-0 type-body-md text-text-secondary">{copy.mechanismBody}</p>
        <p className="m-0 type-body-md text-text-secondary">{copy.footer}</p>
      </Modal>
      <Modal
        open={Boolean(inspector)}
        onOpenChange={(open) => {
          if (!open) setInspector(null);
        }}
        title={inspector ? t(inspector.title) : t("系统说明")}
        footer={
          <Button size="compact" onClick={() => setInspector(null)}>
            {t("关闭")}
          </Button>
        }
      >
        {inspector?.kind === "logs" ? (
          <div className="settings-inspector-panel">
            {systemLogs?.length ? (
              systemLogs.map((entry) => (
                <div key={`${entry.ts}-${entry.message}`} className="settings-inspector-log">
                  <span className="settings-inspector-log__time">{formatTimestamp(entry.ts)}</span>
                  <strong>{entry.level}</strong>
                  <div>
                    <strong>{entry.source}</strong>
                    <span className="settings-inspector-log__message">{entry.message}</span>
                    {entry.context && Object.keys(entry.context).length > 0 ? (
                      <span className="settings-inspector-log__message" data-testid="log-context">
                        {Object.entries(entry.context)
                          .map(([key, value]) => `${key}=${value}`)
                          .join(" · ")}
                      </span>
                    ) : null}
                  </div>
                </div>
              ))
            ) : (
              <div className="settings-inspector-empty">
                <strong>{t("暂无日志")}</strong>
                <span>
                  {t(
                    "这里没有可显示的日志条目。也可能是这次没能读到日志文件——那种情况下，启动输出与诊断导出里会另有痕迹。",
                  )}
                </span>
              </div>
            )}
          </div>
        ) : (
          <div className="settings-inspector-stack">
            <div className="settings-inspector-panel">
              {inspector?.rows.map(([label, value]) => (
                <InspectorRow key={label} label={label} value={value} />
              ))}
            </div>
            {inspector?.groups?.map((group) => (
              <section className="settings-inspector-section" key={group.heading}>
                <h4>{t(group.heading)}</h4>
                <div className="settings-inspector-panel">
                  {group.rows.map(([label, value]) => (
                    <InspectorRow key={`${group.heading}:${label}`} label={label} value={value} />
                  ))}
                </div>
              </section>
            ))}
            {inspector?.details?.map((detail) => (
              <InspectorDetailSection detail={detail} key={detail.label} />
            ))}
          </div>
        )}
      </Modal>
      <ConfirmDialog
        busy={busyAction !== null}
        busyLabel={t("处理中…")}
        cancelLabel={t("取消")}
        confirmLabel={t("确认继续")}
        description={
          confirmation === "clear-key"
            ? t("这会删除已保存的 DeepSeek API 密钥，当前输入框中的草稿不会被保存。")
            : t(
                "这会清除已保存的 DeepSeek API 密钥，并把模型配置、会话模型、接口地址、系统参数、超时与默认单笔风险恢复为默认值；界面语言保持当前语言不变；无法撤销。",
              )
        }
        onClose={() => setConfirmation(null)}
        onConfirm={() => {
          if (confirmation) onConfirm(confirmation);
        }}
        open={confirmation !== null}
        title={confirmation === "clear-key" ? t("清除 DeepSeek API 密钥") : t("恢复默认设置")}
      />
    </>
  );
}
