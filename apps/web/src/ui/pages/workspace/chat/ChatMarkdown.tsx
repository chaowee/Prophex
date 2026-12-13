/**
 * 会话正文的受限 Markdown。
 *
 * 只启用 GFM 的表格/列表/删除线等；不启用 raw HTML（react-markdown 默认转义），
 * 外链与图片地址严格白名单限制为 http / https / mailto，阻断伪协议注入。
 */

import { memo, useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useT } from "@/ui/lib/i18n/ui-language";

const ALLOWED_EXTERNAL_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);
const REMARK_PLUGINS = [remarkGfm];
const LINK_OR_FOOTNOTE_DEF_RE = /^ {0,3}\[[^\]]+\]:/m;
const FENCE_OPEN_RE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const CONTINUATION_LINE_RE = /^(?: {2,}|\t|\s*(?:[-*+]|\d+[.)])\s|\s*>)/;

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

const MarkdownAnchor: NonNullable<Components["a"]> = ({ node, children, href, ...props }) => {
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
};

function useMarkdownComponents(): Components {
  const t = useT();
  return useMemo<Components>(
    () => ({
      a: MarkdownAnchor,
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
    }),
    [t],
  );
}

const MarkdownBlock = memo(function MarkdownBlock({ text, components }: { text: string; components: Components }) {
  return (
    <ReactMarkdown remarkPlugins={REMARK_PLUGINS} components={components}>
      {text}
    </ReactMarkdown>
  );
});

/**
 * 将流式 Markdown 按安全块边界切分，使已稳定的前置段落/表格/代码块命中 memo，
 * 避免每个新 token 都把整篇历史重新解析一遍（O(L²) → O(L)）。
 */
function splitStreamingMarkdownBlocks(text: string): string[] {
  if (text.length === 0 || LINK_OR_FOOTNOTE_DEF_RE.test(text)) return [text];
  const lines = text.split("\n");
  const blocks: string[] = [];
  let blockStart = 0;
  let fenceChar: string | null = null;
  let fenceLen = 0;
  let sawBlankOutsideFence = false;

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i] ?? "";
    if (fenceChar !== null) {
      const trimmed = line.replace(/^ {0,3}/, "");
      if (trimmed.startsWith(fenceChar.repeat(fenceLen)) && trimmed.trimEnd().replaceAll(fenceChar, "") === "") {
        fenceChar = null;
        fenceLen = 0;
      }
      continue;
    }

    if (line.trim() === "") {
      if (i > blockStart) sawBlankOutsideFence = true;
      continue;
    }

    if (sawBlankOutsideFence) {
      sawBlankOutsideFence = false;
      if (!CONTINUATION_LINE_RE.test(line)) {
        const chunk = lines.slice(blockStart, i).join("\n").trimEnd();
        if (chunk.length > 0) blocks.push(chunk);
        blockStart = i;
      }
    }

    const fenceMatch = FENCE_OPEN_RE.exec(line);
    if (fenceMatch) {
      const marker = fenceMatch[1] ?? "";
      const info = fenceMatch[2] ?? "";
      if (!(marker.startsWith("`") && info.includes("`"))) {
        fenceChar = marker[0] ?? "`";
        fenceLen = marker.length;
      }
    }
  }

  const tail = lines.slice(blockStart).join("\n");
  if (tail.trim().length > 0 || blocks.length === 0) blocks.push(tail);
  return blocks;
}

export const ChatMarkdown = memo(function ChatMarkdown({ text }: { text: string }) {
  const components = useMarkdownComponents();
  return (
    <div className="chat-markdown">
      <MarkdownBlock text={text} components={components} />
    </div>
  );
});

export const StreamingChatMarkdown = memo(function StreamingChatMarkdown({ text }: { text: string }) {
  const components = useMarkdownComponents();
  const blocks = useMemo(() => splitStreamingMarkdownBlocks(text), [text]);
  return (
    <div className="chat-markdown">
      {blocks.map((block, index) => (
        <MarkdownBlock key={index} text={block} components={components} />
      ))}
    </div>
  );
});
