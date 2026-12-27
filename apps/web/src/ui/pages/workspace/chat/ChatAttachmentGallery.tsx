/** 用户消息里的图片画廊与查看浮层。
 *
 * 图片走带 token 的 fetch → blob URL（token 不进 URL）；原图只在磁盘上存一份。
 * 查看浮层用既有 `Modal`：portal、Escape、遮罩点击与焦点归还都由它承担。
 */

import { useEffect, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";

import { loadChatAttachmentUrl } from "@/ui/domains/chat/chat-attachment-client";
import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";

function useAttachmentUrl(attachmentId: string) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    setUrl(null);
    loadChatAttachmentUrl(attachmentId)
      .then((next) => {
        if (active) setUrl(next);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [attachmentId, attempt]);

  return { url, failed, retry: () => setAttempt((value) => value + 1) };
}

function AttachmentImage({
  attachment,
  className,
  allowRetry = true,
}: {
  attachment: ChatAttachmentModel;
  className?: string;
  allowRetry?: boolean;
}) {
  const t = useT();
  const { url, failed, retry } = useAttachmentUrl(attachment.attachment_id);
  if (failed) {
    return (
      <span className={className} role="status">
        {t("图片读取失败")}
        {allowRetry ? (
          <Button size="dense" variant="ghost" onClick={retry}>
            {t("重试")}
          </Button>
        ) : null}
      </span>
    );
  }
  if (url === null) {
    return (
      <span className={className} role="status">
        {t("正在读取图片")}
      </span>
    );
  }
  return <img alt={attachment.name} className={className} src={url} />;
}

export function ChatAttachmentGallery({ attachments }: { attachments: ChatAttachmentModel[] }) {
  const t = useT();
  const [openId, setOpenId] = useState<string | null>(null);
  if (attachments.length === 0) return null;
  const open = attachments.find((attachment) => attachment.attachment_id === openId) ?? null;

  return (
    <>
      <ul className="chat-message__attachments" aria-label={t("图片附件")}>
        {attachments.map((attachment) => (
          <li key={attachment.attachment_id}>
            <button
              aria-label={t("查看图片 {name}", { name: attachment.name })}
              className="chat-message__attachment"
              type="button"
              onClick={() => setOpenId(attachment.attachment_id)}
            >
              <AttachmentImage allowRetry={false} attachment={attachment} className="chat-message__attachment-image" />
            </button>
          </li>
        ))}
      </ul>
      <Modal
        open={open !== null}
        title={open ? open.name : t("图片")}
        onOpenChange={(next) => {
          if (!next) setOpenId(null);
        }}
        bodyFlush
        width="media"
      >
        {open ? (
          <div className="chat-attachment-lightbox">
            <AttachmentImage attachment={open} className="chat-attachment-lightbox__image" />
            <p className="chat-attachment-lightbox__meta">
              {open.width} × {open.height} · {(open.bytes / 1024).toFixed(0)} KB
            </p>
          </div>
        ) : null}
      </Modal>
    </>
  );
}
