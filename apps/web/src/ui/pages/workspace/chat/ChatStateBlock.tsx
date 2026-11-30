/** Chat 的空/加载/错误状态块：统一成一个 section + 标题 + 细节 + 出路。
 *
 * 与 `ReportRailEmpty` 同一语法：aria-live、标题说明状态、动作是一条真实出路；
 * 不再用三套居中小字/三个错误盒。tone="error" 只换语义色，不换形状（AGENTS §2）。
 */

import type { ReactNode } from "react";

import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";

/** 会话列表的三态标题：`ChatMessageList` 与 `ChatSessionLibrary` 共用一份，避免两处各写一遍。 */
export const CHAT_SESSION_EMPTY_TITLE = "还没有会话";
export const CHAT_SESSION_LOADING_TITLE = "正在读取会话列表……";
export const CHAT_SESSION_READ_FAILED_TITLE = "会话列表没读到";

export function ChatStateBlock({
  title,
  detail = null,
  tone = "neutral",
  action = null,
  busy = false,
}: {
  title: string;
  /** 细节是词典键或错误事实：渲染时按当前界面语言组装，不缓存句子。 */
  detail?: string | ErrorFact | null;
  tone?: "neutral" | "error";
  action?: ReactNode;
  busy?: boolean;
}) {
  const t = useT();
  return (
    <section className={`chat-state chat-state--${tone}`} aria-live="polite" aria-busy={busy || undefined}>
      <h3 className="chat-state__title">{t(title)}</h3>
      {detail !== null && detail !== "" ? <p className="chat-state__detail">{formatErrorFact(detail)}</p> : null}
      {action !== null ? <div className="chat-state__action">{action}</div> : null}
    </section>
  );
}
