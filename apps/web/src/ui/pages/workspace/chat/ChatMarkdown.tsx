/**
 * 会话正文的受限 Markdown。
 *
 * 只启用 GFM 的表格/列表/删除线等；不启用 raw HTML（react-markdown 默认转义），
 * 外链与图片地址严格白名单限制为 http / https / mailto，阻断伪协议注入。
 */

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useT } from "@/ui/lib/i18n/ui-language";

const ALLOWED_EXTERNAL_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

function sanitizeChatMarkdownUrl(raw: string | undefined): string | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    return ALLOWED_EXTERNAL_PROTOCOLS.has(parsed.protocol) ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export function ChatMarkdown({ text }: { text: string }) {
  const t = useT();
  return (
    <div className="chat-markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node, children, href, ...props }) => {
            void node;
            const safeHref = sanitizeChatMarkdownUrl(href);
            if (safeHref === null) {
              return <span>{children}</span>;
            }
            return (
              <a {...props} href={safeHref} target="_blank" rel="noreferrer noopener">
                {children}
              </a>
            );
          },
          // 不自动加载远程图片（跟踪像素/隐私）：安全地址退化为可点击外链，非法地址退化为纯文本。
          img: ({ src, alt }) => {
            const safeSrc = sanitizeChatMarkdownUrl(src);
            if (safeSrc === null) {
              return <span>{alt || t("图片")}</span>;
            }
            return (
              <a href={safeSrc} target="_blank" rel="noreferrer noopener">
                {alt || safeSrc || t("图片")}
              </a>
            );
          },
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
