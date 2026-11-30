/** Chat 内的折叠块：思考、工具轨迹、压缩摘要共用一套 <details>/<summary>。
 *
 * summary 改 flex 后原生三角会消失，因此显式画一枚 chevron（AGENTS §6「可展开必画指示符」）；
 * 行高/内距走 tool 档令牌，展开体是井。
 */

import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

export function ChatDisclosure({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="chat-message__disclosure">
      <summary className="chat-message__fold">
        <ChevronRight aria-hidden="true" className="chat-message__fold-icon" />
        {summary}
      </summary>
      {children}
    </details>
  );
}
