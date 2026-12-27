/** 图片附件的 HTTP 客户端：原图上传与带 token 的读取。
 *
 * 上传 body 是 File 本身（不 canvas 重编码）；读取用 fetch 拿 blob，token 只进
 * Authorization 同等位置的头，不进 URL。blob URL 缓存在模块里，由面板卸载时统一释放。
 */

import { gatewayAuthHeaders } from "@/ui/lib/gateway-client";
import { tWarn } from "@/ui/lib/i18n/ui-language";
import { getGatewayOrigin } from "@/ui/lib/runtime-config";

import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";

async function errorMessage(response: Response, fallback: string): Promise<string> {
  const body: unknown = await response.json().catch(() => ({}));
  const message = (body as { message?: unknown }).message;
  return typeof message === "string" && message.length > 0 ? message : fallback;
}

/** 上传失败一律用这个类型：调用方据此把错误留在输入区，而不是再弹全局 banner。 */
export class ChatAttachmentUploadError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ChatAttachmentUploadError";
  }
}

function uploadFailure(error: unknown): ChatAttachmentUploadError {
  if (error instanceof DOMException && error.name === "AbortError") {
    return new ChatAttachmentUploadError(tWarn("图片上传已取消。"));
  }
  if (error instanceof TypeError) {
    // fetch 在 CORS 预检/网络层失败时只给 TypeError，没有 Response。
    return new ChatAttachmentUploadError(tWarn("图片没有上传：网关不可达或跨源请求被拒绝。"));
  }
  if (error instanceof Error && error.message.length > 0) {
    return new ChatAttachmentUploadError(error.message);
  }
  return new ChatAttachmentUploadError(tWarn("图片上传失败。"));
}

const ATTACHMENT_UPLOAD_TIMEOUT_MS = 60_000;
const ATTACHMENT_READ_TIMEOUT_MS = 30_000;

function withTimeoutSignal(
  timeoutMs: number,
  externalSignal?: AbortSignal,
): {
  signal: AbortSignal;
  timedOut: () => boolean;
  cleanup: () => void;
} {
  const controller = new AbortController();
  let didTimeout = false;
  const timer = window.setTimeout(() => {
    didTimeout = true;
    controller.abort();
  }, timeoutMs);
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }
  return {
    signal: controller.signal,
    timedOut: () => didTimeout,
    cleanup: () => {
      window.clearTimeout(timer);
      externalSignal?.removeEventListener("abort", onExternalAbort);
    },
  };
}

export async function uploadChatAttachment(
  sessionId: string,
  file: File,
  signal?: AbortSignal,
): Promise<ChatAttachmentModel> {
  const timeout = withTimeoutSignal(ATTACHMENT_UPLOAD_TIMEOUT_MS, signal);
  try {
    let response: Response;
    try {
      response = await fetch(
        `${getGatewayOrigin()}/api/v1/chat/sessions/${encodeURIComponent(sessionId)}/attachments`,
        {
          method: "POST",
          headers: gatewayAuthHeaders({
            "Content-Type": file.type || "application/octet-stream",
            "X-Prophex-Filename": encodeURIComponent(file.name),
          }),
          body: file,
          signal: timeout.signal,
        },
      );
    } catch (error) {
      if (timeout.timedOut()) {
        throw new ChatAttachmentUploadError(tWarn("图片上传超时，请重试。"));
      }
      throw uploadFailure(error);
    }
    if (!response.ok) {
      throw new ChatAttachmentUploadError(await errorMessage(response, tWarn("图片上传失败")));
    }
    try {
      const envelope = (await response.json()) as { data: ChatAttachmentModel };
      return envelope.data;
    } catch (error) {
      if (timeout.timedOut()) {
        throw new ChatAttachmentUploadError(tWarn("图片上传超时，请重试。"));
      }
      throw uploadFailure(error);
    }
  } finally {
    timeout.cleanup();
  }
}

const attachmentUrlCache = new Map<string, Promise<string>>();

/** 取一张历史图片的 blob URL；带 token 的 fetch 结果缓存在模块里。 */
export function loadChatAttachmentUrl(attachmentId: string): Promise<string> {
  const cached = attachmentUrlCache.get(attachmentId);
  if (cached) return cached;
  const promise = (async () => {
    const timeout = withTimeoutSignal(ATTACHMENT_READ_TIMEOUT_MS);
    try {
      let response: Response;
      try {
        response = await fetch(`${getGatewayOrigin()}/api/v1/chat/attachments/${encodeURIComponent(attachmentId)}`, {
          headers: gatewayAuthHeaders(),
          signal: timeout.signal,
        });
      } catch {
        if (timeout.timedOut()) {
          throw new Error(tWarn("图片读取超时，请重试。"));
        }
        throw new Error(tWarn("图片读取失败：网关不可达或跨源请求被拒绝。"));
      }
      if (!response.ok) {
        throw new Error(await errorMessage(response, tWarn("图片读取失败")));
      }
      try {
        return URL.createObjectURL(await response.blob());
      } catch {
        if (timeout.timedOut()) {
          throw new Error(tWarn("图片读取超时，请重试。"));
        }
        throw new Error(tWarn("图片读取失败：网关不可达或跨源请求被拒绝。"));
      }
    } finally {
      timeout.cleanup();
    }
  })();
  attachmentUrlCache.set(attachmentId, promise);
  promise.catch(() => attachmentUrlCache.delete(attachmentId));
  return promise;
}

/** 会话面板卸载时释放所有 blob URL（缓存只活在这个面板的生命周期里）。 */
export function clearChatAttachmentUrls(): void {
  for (const promise of attachmentUrlCache.values()) {
    promise.then(
      (url) => URL.revokeObjectURL(url),
      (error: unknown) => {
        void error;
      },
    );
  }
  attachmentUrlCache.clear();
}
