/**
 * 草稿页签的会话 ID。
 *
 * 空白页签在首条消息发送前不创建服务端会话，但它从出生起就持有一个未来的
 * `session_id`——与网关生成格式一致（`chat_` + 12 位 hex）。晋升为服务端会话时
 * 只改页签的 kind，ID 不变，因此草稿键、DOM id、SSE 目标都不需要迁移。
 */

const SESSION_ID_BYTES = 6;

export const CHAT_SESSION_ID_PATTERN = /^chat_[0-9a-f]{12}$/;

export function createDraftSessionId(): string {
  const bytes = new Uint8Array(SESSION_ID_BYTES);
  globalThis.crypto.getRandomValues(bytes);
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `chat_${hex}`;
}
