/**
 * Chat 面板顶部状态与错误横幅：统一处理可手动关闭的告警、断流与提示条。
 */

import { useEffect, useState } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

export function ChatPanelBanners({
  activeTabId,
  composerModelEmpty,
  settingsLoadFailed,
  libraryOpen,
  hasItems,
  streamError,
  streamNotice,
  actionError,
  projectionError,
  listError,
  streamStatus,
  onRetrySettings,
  onClearStreamError,
  onClearStreamNotice,
  onClearActionError,
  onRetryProjection,
  onRetrySessions,
  onRetryConnection,
}: {
  activeTabId: string | null;
  composerModelEmpty: boolean;
  settingsLoadFailed: boolean;
  libraryOpen: boolean;
  hasItems: boolean;
  streamError: ErrorFact | null;
  streamNotice: string | null;
  actionError: ErrorFact | null;
  projectionError: ErrorFact | null;
  listError: ErrorFact | null;
  streamStatus: string;
  onRetrySettings?: () => void;
  onClearStreamError: () => void;
  onClearStreamNotice: () => void;
  onClearActionError: () => void;
  onRetryProjection: () => void;
  onRetrySessions: () => void;
  onRetryConnection: () => void;
}) {
  const t = useT();
  const [dismissed, setDismissed] = useState<string | null>(null);

  useEffect(() => {
    setDismissed(null);
  }, [activeTabId, projectionError, listError, streamStatus]);

  const dismissKey = (kind: string) => `${kind}:${activeTabId}`;
  const renderDismissible = (
    key: string,
    className: string,
    role: "alert" | "status",
    message: string,
    actionLabel: string,
    onAction: () => void,
  ) =>
    dismissed === key ? null : (
      <div className={className} role={role}>
        <span>{message}</span>
        <div className="flex items-center gap-1">
          <Button variant="quiet" size="dense" onClick={onAction}>
            {actionLabel}
          </Button>
          <Button variant="quiet" size="dense" onClick={() => setDismissed(key)}>
            {t("关闭")}
          </Button>
        </div>
      </div>
    );

  return (
    <>
      {settingsLoadFailed && composerModelEmpty ? (
        <div className="chat-panel__error" role="alert">
          <span>{t("默认会话模型配置没读到，暂时无法发送。")}</span>
          {onRetrySettings ? (
            <Button variant="quiet" size="dense" onClick={onRetrySettings}>
              {t("重试")}
            </Button>
          ) : null}
        </div>
      ) : null}
      {streamError !== null ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(streamError)}</span>
          <Button variant="quiet" size="dense" onClick={onClearStreamError}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {streamNotice !== null ? (
        <div className="chat-panel__notice" role="status">
          <span>{streamNotice}</span>
          <Button variant="quiet" size="dense" onClick={onClearStreamNotice}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {actionError !== null ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(actionError)}</span>
          <Button variant="quiet" size="dense" onClick={onClearActionError}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {projectionError !== null && hasItems
        ? renderDismissible(
            dismissKey("proj"),
            "chat-panel__error",
            "alert",
            formatErrorFact(projectionError),
            t("重试"),
            onRetryProjection,
          )
        : null}
      {listError !== null && activeTabId !== null && !libraryOpen
        ? renderDismissible(
            dismissKey("list"),
            "chat-panel__error",
            "alert",
            formatErrorFact(listError),
            t("重试"),
            onRetrySessions,
          )
        : null}
      {streamStatus === "stalled"
        ? renderDismissible(
            dismissKey("stalled"),
            "chat-panel__stalled",
            "status",
            t("连接已断开，本轮可能仍在生成。"),
            t("重新连接"),
            onRetryConnection,
          )
        : null}
    </>
  );
}
