import { useT } from "@/ui/lib/i18n/ui-language";

import { ChatDisclosure } from "./ChatDisclosure";
import { StreamingChatMarkdown } from "./ChatMarkdown";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";

interface ChatMessageStreamingDraftProps {
  streaming: ChatStreamingDraft;
  streamStatus: ChatStreamStatus;
}

export function ChatMessageStreamingDraft({ streaming, streamStatus }: ChatMessageStreamingDraftProps) {
  const t = useT();
  const liveTool = streaming.toolTrace[streaming.toolTrace.length - 1] ?? null;

  return (
    <div className="chat-message chat-message--assistant" data-streaming="true">
      {streaming.compactionCount > 0 ? (
        <p className="chat-message__trace-inline">
          {t("早期对话已压缩（{count} 条）", { count: streaming.compactionCount })}
        </p>
      ) : null}
      {streaming.stepNotice !== null ? (
        <p className="chat-message__trace-inline">
          {t("已进行到第 {step} 步，仍在查；可随时停止。", { step: streaming.stepNotice })}
        </p>
      ) : null}
      {streaming.thinking.length > 0 ? (
        <div className="chat-message__thinking">
          <ChatDisclosure summary={t("思考过程")}>
            <p className="chat-message__thinking-body">{streaming.thinking}</p>
          </ChatDisclosure>
        </div>
      ) : null}
      {liveTool !== null ? (
        <p className="chat-message__trace-inline">
          {t("工具 {name}", { name: liveTool.name })}
          {liveTool.args_summary ? ` · ${liveTool.args_summary}` : ""}
          {liveTool.status === "error" ? t(" · 失败") : liveTool.status === "ok" ? t(" · 完成") : t(" · 执行中")}
          {streaming.toolTrace.length > 1 ? t(" · 共 {count} 项", { count: streaming.toolTrace.length }) : ""}
          {liveTool.as_of ? ` · ${liveTool.as_of}` : ""}
          {liveTool.source ? ` · ${liveTool.source}` : ""}
          {liveTool.truncated ? t(" · 截断") : ""}
        </p>
      ) : null}
      <div className="chat-message__bubble">
        {streaming.text.length > 0 ? (
          <StreamingChatMarkdown text={streaming.text} />
        ) : (
          <span className="chat-message__bubble--muted shimmer-text">
            {streamStatus === "connecting"
              ? t("正在连接……")
              : streamStatus === "reconnecting"
                ? t("正在重连……")
                : t("正在生成……")}
          </span>
        )}
      </div>
    </div>
  );
}
