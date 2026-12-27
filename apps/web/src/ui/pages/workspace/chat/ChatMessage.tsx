/**
 * Chat 消息流里的单条渲染。
 *
 * 状态诚实性的落点：空结果/失败/截断分开说（工具轨迹里 is_error/truncated 照实展示）；
 * 「会话观点」由正文自带（服务端契约），这里不加工内容；思考块与工具轨迹都走
 * `ChatDisclosure`（原生 details/summary）——详情读的是投影里的**原文结果预览**。
 */

import { memo } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { ChatAttachmentGallery } from "./ChatAttachmentGallery";
import { ChatDisclosure } from "./ChatDisclosure";
import { ChatMarkdown } from "./ChatMarkdown";
import type { ChatUiItem } from "@/ui/domains/chat/chat-types";
import type {
  ChatUiAssistantMessage,
  ChatUiCompactionSeparator,
  ChatUiErrorItem,
  ChatUiGenerating,
  ChatUiTurnNotice,
  ChatUiUserMessage,
} from "@/generated/gateway-response-contracts";

export const ChatMessageRow = memo(function ChatMessageRow({
  item,
  referencedReports,
}: {
  item: ChatUiItem;
  referencedReports: Record<string, string>;
}) {
  switch (item.kind) {
    case "user":
      return <UserMessage item={item} referencedReports={referencedReports} />;
    case "assistant":
      return <AssistantMessage item={item} />;
    case "compaction":
      return <CompactionSeparator item={item} />;
    case "generating":
      return <GeneratingPlaceholder item={item} />;
    case "error":
      return <ErrorItem item={item} />;
    case "turn_notice":
      return <TurnNotice item={item} />;
    default:
      return null;
  }
});

function TurnNotice({ item }: { item: ChatUiTurnNotice }) {
  return (
    <div className="chat-turn-notice" data-seq={item.seq} role="status">
      {item.message}
    </div>
  );
}

function UserMessage({
  item,
  referencedReports,
}: {
  item: ChatUiUserMessage;
  referencedReports: Record<string, string>;
}) {
  const t = useT();
  return (
    <div className="chat-message chat-message--user" data-message-id={item.message_id} data-seq={item.seq}>
      <ChatAttachmentGallery attachments={item.attachments ?? []} />
      {item.content.length > 0 ? <div className="chat-message__bubble">{item.content}</div> : null}
      {item.edited ? <p className="chat-message__edited">{t("已编辑")}</p> : null}
      {item.referenced_report_ids.length > 0 ? (
        <ul className="chat-message__chips" aria-label={t("引用报告")}>
          {item.referenced_report_ids.map((reportId) => (
            <li key={reportId} className="chat-message__chip" data-report-id={reportId}>
              {referencedReports[reportId] || reportId}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function AssistantMessage({ item }: { item: ChatUiAssistantMessage }) {
  const t = useT();
  const partialNote = item.partial
    ? item.finish_reason === "cancelled"
      ? t("已停止生成；以下为已生成内容。")
      : item.finish_reason === "failed"
        ? t("生成中断；以下为已生成内容。")
        : t("内容未完成。")
    : null;
  return (
    <div className="chat-message chat-message--assistant" data-message-id={item.message_id} data-seq={item.seq}>
      {item.thinking !== null && item.thinking.length > 0 ? (
        <div className="chat-message__thinking">
          <ChatDisclosure summary={t("思考过程")}>
            <p className="chat-message__thinking-body">{item.thinking}</p>
          </ChatDisclosure>
        </div>
      ) : null}
      {item.text.length > 0 ? (
        <div className="chat-message__bubble">
          <ChatMarkdown text={item.text} />
        </div>
      ) : (
        <div className="chat-message__bubble chat-message__bubble--muted">{t("（没有正文）")}</div>
      )}
      {partialNote !== null ? <p className="chat-message__status">{partialNote}</p> : null}
      {item.finish_reason === "length" ? (
        <p className="chat-message__trace-inline">{t("回答被最大输出长度截断；可让助手继续。")}</p>
      ) : null}
      {item.tool_trace.length > 0 ? (
        <div className="chat-message__trace">
          <ChatDisclosure summary={t("工具轨迹（{count}）", { count: item.tool_trace.length })}>
            <ul className="chat-message__trace-list">
              {item.tool_trace.map((entry) => (
                <li key={entry.call_id} className="chat-message__trace-row">
                  <span className="chat-message__trace-name">{entry.name}</span>
                  {entry.is_error ? (
                    <span className="chat-message__trace-flag chat-message__trace-flag--error">{t("失败")}</span>
                  ) : null}
                  {entry.truncated ? <span className="chat-message__trace-flag">{t("截断")}</span> : null}
                  {entry.as_of ? <span className="chat-message__trace-meta">as_of {entry.as_of}</span> : null}
                  {entry.source ? (
                    <span className="chat-message__trace-meta">{t("来源 {source}", { source: entry.source })}</span>
                  ) : null}
                  <code className="chat-message__trace-args">{entry.arguments_summary}</code>
                  {entry.result_preview ? <p className="chat-message__trace-preview">{entry.result_preview}</p> : null}
                </li>
              ))}
            </ul>
          </ChatDisclosure>
        </div>
      ) : null}
    </div>
  );
}

function CompactionSeparator({ item }: { item: ChatUiCompactionSeparator }) {
  const t = useT();
  return (
    <div className="chat-message chat-message--compaction" data-seq={item.seq}>
      <ChatDisclosure summary={t("早期对话已压缩（{count} 条）", { count: item.shadowed_count })}>
        <p className="chat-message__summary">{item.summary}</p>
      </ChatDisclosure>
    </div>
  );
}

function GeneratingPlaceholder({ item }: { item: ChatUiGenerating }) {
  // 生成中占位：服务器侧未闭合 turn 的投影。重开抽屉/刷新后看到它，
  // 说明有一个 turn 还在跑——界面不假装没有事在发生。
  const t = useT();
  return (
    <div className="chat-message chat-message--generating" data-seq={item.seq} role="status">
      {t("正在生成（模型 {model}）……", { model: item.model ?? "—" })}
    </div>
  );
}

function ErrorItem({ item }: { item: ChatUiErrorItem }) {
  return (
    <div className="chat-message chat-message--error" data-seq={item.seq} role="alert">
      {item.message || item.code}
    </div>
  );
}
