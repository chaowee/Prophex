/** 图片选择的前置校验与附件预算常量（直接引用自动生成的网关契约真源）。 */

import {
  CHAT_ATTACHMENT_MAX_BYTES,
  CHAT_ATTACHMENT_MAX_PER_MESSAGE,
  CHAT_ATTACHMENT_MAX_TOTAL_BYTES,
  CHAT_ATTACHMENT_MIME_TYPES,
  type OutputLanguage,
} from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";

export const MAX_CHAT_ATTACHMENT_BYTES = CHAT_ATTACHMENT_MAX_BYTES;
export const MAX_CHAT_ATTACHMENTS = CHAT_ATTACHMENT_MAX_PER_MESSAGE;
export const MAX_CHAT_ATTACHMENTS_TOTAL_BYTES = CHAT_ATTACHMENT_MAX_TOTAL_BYTES;
export { CHAT_ATTACHMENT_MIME_TYPES };

const MIME_LABEL = "PNG、JPEG、WebP";

export function validateAttachmentFiles(
  files: File[],
  existing: File[],
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (files.length === 0) return null;
  if (existing.length + files.length > MAX_CHAT_ATTACHMENTS) {
    return translate("一条消息最多 {count} 张图片。", language, { count: MAX_CHAT_ATTACHMENTS });
  }
  const total = [...existing, ...files].reduce((sum, file) => sum + file.size, 0);
  if (total > MAX_CHAT_ATTACHMENTS_TOTAL_BYTES) {
    return translate("图片合计不能超过 {mb} MB。", language, {
      mb: MAX_CHAT_ATTACHMENTS_TOTAL_BYTES / (1024 * 1024),
    });
  }
  for (const file of files) {
    if (file.type && !CHAT_ATTACHMENT_MIME_TYPES.includes(file.type as (typeof CHAT_ATTACHMENT_MIME_TYPES)[number])) {
      return translate("只支持 {types} 图片；GIF、HEIC 等格式请先转换。", language, {
        types: translate(MIME_LABEL, language),
      });
    }
    if (file.size > MAX_CHAT_ATTACHMENT_BYTES) {
      return translate("「{name}」超过 {mb} MB；请先裁剪或压缩。", language, {
        name: file.name,
        mb: MAX_CHAT_ATTACHMENT_BYTES / (1024 * 1024),
      });
    }
  }
  return null;
}
