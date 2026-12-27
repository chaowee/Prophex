import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";

type ChatDraftAttachmentStatus = "local" | "uploading" | "ready" | "error";

/** 一张待发送图片：本地 File + 预览 URL；已有会话时上传成功后才带 attachment 元数据。 */
export interface ChatDraftAttachment {
  localId: string;
  file: File;
  previewUrl: string;
  attachment: ChatAttachmentModel | null;
  status: ChatDraftAttachmentStatus;
  error: string | null;
}
