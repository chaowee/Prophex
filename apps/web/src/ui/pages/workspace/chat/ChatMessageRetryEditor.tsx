import { Pencil, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { Button } from "@/ui/primitives/button";
import { IconButton } from "@/ui/primitives/icon-button";
import { Textarea } from "@/ui/primitives/textarea/Textarea";

import type { ChatUiItem } from "@/ui/domains/chat/chat-types";

interface ChatMessageRetryEditorProps {
  activeSessionId: string | null;
  isVisible: boolean;
  items: ChatUiItem[];
  retryableTurnId: string | null;
  isStreaming: boolean;
  isLoadingMessages: boolean;
  onRetryTurn: () => Promise<void>;
  onEditTurn: (content: string) => Promise<void>;
}

export function ChatMessageRetryEditor({
  activeSessionId,
  isVisible,
  items,
  retryableTurnId,
  isStreaming,
  isLoadingMessages,
  onRetryTurn,
  onEditTurn,
}: ChatMessageRetryEditorProps) {
  const t = useT();
  const [isEditing, setIsEditing] = useState(false);
  const [editDraft, setEditDraft] = useState("");
  const editFormRef = useRef<HTMLFormElement | null>(null);

  useEffect(() => {
    if (!isEditing) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const form = editFormRef.current;
      if (form === null || !form.contains(document.activeElement)) return;
      event.preventDefault();
      event.stopPropagation();
      setIsEditing(false);
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [isEditing]);

  useEffect(() => {
    setIsEditing(false);
    setEditDraft("");
  }, [activeSessionId, isVisible]);

  const showRetryControls = retryableTurnId !== null && !isStreaming && !isLoadingMessages && !isEditing;

  return (
    <>
      {showRetryControls ? (
        <div className="chat-panel__retry">
          <IconButton
            icon={<RefreshCw />}
            label={t("重新生成")}
            size="dense"
            variant="subtle"
            onClick={() => {
              void onRetryTurn().catch((error: unknown) => {
                logger.debug("chat retry turn rejected", { error: String(error) });
              });
            }}
          />
          <IconButton
            icon={<Pencil />}
            label={t("编辑重发")}
            size="dense"
            variant="subtle"
            onClick={() => {
              const lastUser = [...items].reverse().find((item) => item.kind === "user");
              setEditDraft(lastUser?.kind === "user" ? lastUser.content : "");
              setIsEditing(true);
            }}
          />
        </div>
      ) : null}
      {isEditing && !isStreaming ? (
        <form
          ref={editFormRef}
          className="chat-panel__edit"
          data-chat-inner-layer="true"
          onSubmit={(event) => {
            event.preventDefault();
            const trimmed = editDraft.trim();
            if (!trimmed) return;
            void onEditTurn(trimmed).then(
              () => setIsEditing(false),
              () => undefined,
            );
          }}
        >
          <Textarea
            aria-label={t("编辑最后一条消息")}
            className="chat-panel__edit-input resize-none"
            rows={3}
            value={editDraft}
            onChange={(event) => setEditDraft(event.target.value)}
          />
          <div className="chat-panel__retry">
            <Button variant="solid" size="dense" type="submit" disabled={editDraft.trim().length === 0}>
              {t("保存并重发")}
            </Button>
            <Button variant="quiet" size="dense" onClick={() => setIsEditing(false)}>
              {t("取消")}
            </Button>
          </div>
        </form>
      ) : null}
    </>
  );
}
