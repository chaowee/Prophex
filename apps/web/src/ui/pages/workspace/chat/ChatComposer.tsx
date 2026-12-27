/**
 * Chat 输入区：文本、发送/停止、模型下拉、联网开关、引用报告按钮与 chips。
 * 发送后清空引用 chips——内容已随消息落库（引用内容留在历史里）。
 *
 * 输入区是一张井卡：文本域不再有自己的边框/白底/拖拽角，整排控件统一 28px；
 * 联网从原生 checkbox 采用与图表工具栏同族的 aria-pressed 切换按钮。
 */

import { ArrowUp, CircleAlert, FileText, Globe, ImagePlus, Square, X } from "lucide-react";
import {
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type FormEvent,
  type KeyboardEvent,
  type RefObject,
} from "react";

import { chatModelLabel } from "@/ui/lib/chat-model-label";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { Select } from "@/ui/primitives/select/Select";
import { Textarea } from "@/ui/primitives/textarea/Textarea";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatReportCompactSummary } from "../report-row-meta";
import { CHAT_ATTACHMENT_MIME_TYPES, MAX_CHAT_ATTACHMENTS } from "./chat-attachment-files";
import type { ChatReferenceCandidate } from "@/ui/domains/chat/chat-types";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import { ChatContextMeter } from "./ChatContextMeter";
import type { ChatDraftAttachment } from "./chat-draft-types";

interface ChatComposerDraftProps {
  /** 草稿由会话面板按页签保存；这里只受控显示并上报。 */
  value: string;
  pendingReferences: string[];
  attachments: ChatDraftAttachment[];
  attachmentError: string | null;
  /** 当前模型/网关不能附图时的原因；有值时附件入口禁用。 */
  attachmentHint: string | null;
  attachmentsEnabled: boolean;
  /** 有会话可承接重试时才显示「重试」；草稿页签只能说「再次发送时会重试」。 */
  canRetryFailed: boolean;
  context: ChatContextUsage | null;
  contextMeterCloseSignal?: number;
  onContextMeterOpen?: () => void;
}

interface ChatComposerSessionProps {
  availableModels: string[];
  /** 能读图的模型 id；空清单表示网关没报告，不把任何模型标成「仅文本」。 */
  visionModels: string[];
  sessionModel: string;
  sessionWebEnabled: boolean;
  reports: ChatReferenceCandidate[];
  referencedReports: Record<string, string>;
  referencePickerOpen: boolean;
  referenceButtonRef?: RefObject<HTMLButtonElement | null>;
  workspaceSymbol?: string | null;
  workspaceTimeframe?: string | null;
}

interface ChatComposerActionsProps {
  onValueChange: (value: string) => void;
  onAddAttachments: (files: File[]) => void;
  onRemoveAttachment: (localId: string) => void;
  onRetryFailedAttachments: () => void;
  onRemoveReference: (reportId: string) => void;
  onSend: (content: string, referencedReportIds: string[]) => Promise<void>;
  onSessionModelChange: (model: string) => void;
  onSessionWebEnabledChange: (webEnabled: boolean) => void;
  onStop: () => void;
  onToggleReferencePicker: () => void;
}

interface ChatComposerStatusProps {
  disabled: boolean;
  isStreaming: boolean;
  isStopping: boolean;
}

interface ChatComposerProps {
  draft: ChatComposerDraftProps;
  session: ChatComposerSessionProps;
  actions: ChatComposerActionsProps;
  status: ChatComposerStatusProps;
}

export function ChatComposer({ draft, session, actions, status }: ChatComposerProps) {
  const {
    value,
    pendingReferences,
    attachments,
    attachmentError,
    attachmentHint,
    attachmentsEnabled,
    canRetryFailed,
    context,
    contextMeterCloseSignal = 0,
    onContextMeterOpen,
  } = draft;
  const {
    availableModels,
    visionModels,
    sessionModel,
    sessionWebEnabled,
    reports,
    referencedReports,
    referencePickerOpen,
    referenceButtonRef,
    workspaceSymbol,
    workspaceTimeframe,
  } = session;
  const {
    onValueChange,
    onAddAttachments,
    onRemoveAttachment,
    onRetryFailedAttachments,
    onRemoveReference,
    onSend,
    onSessionModelChange,
    onSessionWebEnabledChange,
    onStop,
    onToggleReferencePicker,
  } = actions;
  const { disabled, isStreaming, isStopping } = status;
  const t = useT();
  const language = useUiLanguage();
  const [sending, setSending] = useState(false);
  const compositionEndAtRef = useRef(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const attachmentBlocksSend = attachments.some((attachment) => attachment.status === "uploading");
  const uploadingCount = attachments.filter((attachment) => attachment.status === "uploading").length;
  const failedCount = attachments.filter((attachment) => attachment.status === "error").length;
  const hasDraftContent = value.trim().length > 0 || attachments.length > 0;
  const canSendAttachments = attachments.length === 0 || attachmentsEnabled;

  const sendDraft = async () => {
    const trimmed = value.trim();
    if (
      (trimmed.length === 0 && attachments.length === 0) ||
      disabled ||
      isStreaming ||
      sending ||
      attachmentBlocksSend ||
      !canSendAttachments
    ) {
      return;
    }
    setSending(true);
    try {
      await onSend(trimmed, pendingReferences);
    } catch {
      // 发送没有被网关接受：保留输入、引用 chips 与附件失败汇总，不在这里重复报错。
    } finally {
      setSending(false);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void sendDraft();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Shift+Enter 换行；Alt/AltGraph 留给输入法/浏览器；Ctrl/Cmd+Enter 与 Enter 同义。
    if (event.key !== "Enter" || event.shiftKey || event.altKey) return;
    const native = event.nativeEvent;
    // 中文/日文输入法选词时的 Enter 不能发送（keyCode 229 是旧引擎的兼容信号）。
    if (native.isComposing || Reflect.get(native, "keyCode") === 229) return;
    // Safari 在 compositionend 之后才送 closing keydown：10ms 内也当输入法处理。
    if (Date.now() - compositionEndAtRef.current < 10) return;
    // 生成中允许继续起草；Enter 是换行，不发送。
    if (isStreaming) return;
    event.preventDefault();
    if (event.repeat) return;
    void sendDraft();
  };

  const hasDraft = hasDraftContent && !disabled && !attachmentBlocksSend && canSendAttachments;
  const addFiles = (files: File[]) => {
    if (files.length > 0) onAddAttachments(files);
  };
  const handlePaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const files = Array.from(event.clipboardData.files);
    if (files.length > 0 && attachmentsEnabled) {
      // 截图粘贴的主路径：不要把图片当文件路径塞进正文。
      event.preventDefault();
      addFiles(files);
    }
  };
  const handleDrop = (event: DragEvent<HTMLFormElement>) => {
    // 无论能不能收，都先拦住浏览器“把文件当页面打开”的默认行为。
    event.preventDefault();
    if (!attachmentsEnabled) return;
    const files = Array.from(event.dataTransfer.files);
    if (files.length > 0) addFiles(files);
  };

  return (
    <form
      className="chat-composer"
      onDragOver={(event) => event.preventDefault()}
      onDrop={handleDrop}
      onSubmit={submit}
    >
      <input
        ref={fileInputRef}
        accept={CHAT_ATTACHMENT_MIME_TYPES.join(",")}
        className="chat-composer__file-input"
        multiple
        type="file"
        onChange={(event) => {
          addFiles(Array.from(event.target.files ?? []));
          event.target.value = "";
        }}
      />
      {attachments.length > 0 ? (
        <ul
          className={
            attachmentsEnabled
              ? "chat-composer__attachments"
              : "chat-composer__attachments chat-composer__attachments--blocked"
          }
          aria-label={t("待发送图片")}
        >
          {attachments.map((attachment) => (
            <li key={attachment.localId} className={`chat-composer__attachment is-${attachment.status}`}>
              {attachment.previewUrl ? (
                <img alt={attachment.file.name} src={attachment.previewUrl} />
              ) : (
                <span className="chat-composer__attachment-placeholder">{t("图片")}</span>
              )}
              {attachment.status === "error" ? (
                <span
                  aria-hidden="true"
                  className="chat-composer__attachment-badge"
                  title={attachment.error ?? t("图片未上传")}
                >
                  <CircleAlert size={12} />
                </span>
              ) : null}
              <button
                aria-label={t("移除 {name}", { name: attachment.file.name })}
                className="chat-composer__attachment-remove"
                type="button"
                onClick={() => onRemoveAttachment(attachment.localId)}
              >
                <X aria-hidden="true" size={12} />
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {uploadingCount > 0 ? (
        <p className="chat-composer__attachments-summary" role="status">
          {t("正在上传 {count} 张图片…", { count: uploadingCount })}
        </p>
      ) : null}
      {failedCount > 0 ? (
        <p className="chat-composer__attachments-summary is-error" role="alert">
          {t("{count} 张图片未上传", { count: failedCount })}
          {canRetryFailed ? (
            <button className="chat-composer__attachments-retry" type="button" onClick={onRetryFailedAttachments}>
              {t("重试")}
            </button>
          ) : (
            <span>{t(" · 再次发送时会重试")}</span>
          )}
        </p>
      ) : null}
      {attachmentError !== null ? (
        <p className="chat-composer__attachment-error" role="alert">
          {attachmentError}
        </p>
      ) : null}
      {attachmentHint !== null ? <p className="chat-composer__attachment-hint">{attachmentHint}</p> : null}
      {pendingReferences.length > 0 ? (
        <ul className="chat-composer__chips" aria-label={t("待引用报告")}>
          {pendingReferences.map((reportId) => {
            const report = reports.find((item) => item.report_id === reportId);
            const isStrategic = report?.kind === "strategic_research" || reportId.startsWith("res_");
            const chipLabel = report
              ? isStrategic
                ? t("战略研报 · {title}", {
                    title: (report.title || report.symbol || reportId).slice(0, 26),
                  })
                : formatReportCompactSummary(
                    report as Pick<
                      ReportRecordResponse,
                      "symbol" | "status" | "summary" | "ruling_state" | "selected_plan_setup" | "selected_plan_grade"
                    >,
                    {
                      includeSymbol: true,
                      language,
                    },
                  )
              : referencedReports[reportId] || reportId;
            return (
              <li key={reportId} className="chat-composer__chip" data-report-id={reportId}>
                {chipLabel}
                <button
                  type="button"
                  className="chat-composer__chip-remove"
                  aria-label={t("移除引用 {id}", { id: chipLabel })}
                  onClick={() => onRemoveReference(reportId)}
                >
                  <X aria-hidden="true" size={12} />
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
      {workspaceSymbol ? (
        <div className="chat-composer__context-bar" data-testid="chat-workspace-context">
          {workspaceTimeframe
            ? `${workspaceSymbol} · ${formatTimeframeLabel(workspaceTimeframe, language)}`
            : workspaceSymbol}
        </div>
      ) : null}
      <Textarea
        aria-label={t("聊天输入")}
        bare
        className="chat-composer__input"
        rows={2}
        value={value}
        onChange={(event) => onValueChange(event.target.value)}
        onCompositionStart={() => {
          compositionEndAtRef.current = 0;
        }}
        onCompositionEnd={() => {
          compositionEndAtRef.current = Date.now();
        }}
        onKeyDown={handleKeyDown}
        onPaste={handlePaste}
        placeholder={t("问点什么，或引用一份报告再问……")}
        disabled={disabled}
      />
      <div className="chat-composer__controls">
        <Select
          ariaLabel={t("本会话模型")}
          size="dense"
          value={sessionModel}
          variant="quiet"
          disabled={disabled}
          options={[
            ...(sessionModel && !availableModels.includes(sessionModel)
              ? [{ value: sessionModel, label: t("{model}（未在 /models）", { model: sessionModel }) }]
              : []),
            ...availableModels.map((model) => ({
              value: model,
              label: chatModelLabel(model, visionModels),
            })),
          ]}
          onValueChange={onSessionModelChange}
        />
        <Button
          aria-pressed={sessionWebEnabled}
          className="chat-composer__web-toggle gap-1"
          disabled={disabled}
          leadingIcon={<Globe aria-hidden="true" size={13} />}
          size="dense"
          variant={sessionWebEnabled ? "solid" : "quiet"}
          onClick={() => onSessionWebEnabledChange(!sessionWebEnabled)}
        >
          {t("联网")}
        </Button>
        <div className="chat-composer__controls-end">
          <ChatContextMeter
            context={context}
            model={sessionModel}
            forceCloseSignal={contextMeterCloseSignal}
            onOpen={onContextMeterOpen}
          />
          <Button
            aria-label={t("添加图片")}
            className="chat-composer__attach w-7 px-0"
            disabled={disabled || !attachmentsEnabled || attachments.length >= MAX_CHAT_ATTACHMENTS}
            leadingIcon={<ImagePlus aria-hidden="true" size={14} />}
            size="dense"
            title={attachmentHint ? undefined : t("添加图片（PNG/JPEG/WebP，最多 4 张）")}
            variant="quiet"
            onClick={() => fileInputRef.current?.click()}
          />
          <Button
            ref={referenceButtonRef}
            aria-controls="chat-reference-picker"
            aria-expanded={referencePickerOpen}
            className="chat-composer__reference gap-1"
            variant={referencePickerOpen ? "solid" : "quiet"}
            size="dense"
            leadingIcon={<FileText aria-hidden="true" size={13} />}
            onClick={onToggleReferencePicker}
            disabled={disabled}
          >
            {t("引用报告")}
          </Button>
          {isStreaming ? (
            <Button
              aria-busy={isStopping || undefined}
              aria-label={isStopping ? t("正在停止") : t("停止")}
              className="chat-composer__send w-7 px-0"
              disabled={isStopping}
              leadingIcon={<Square aria-hidden="true" fill="currentColor" size={12} />}
              size="dense"
              variant="solid"
              onClick={onStop}
            />
          ) : (
            <Button
              aria-busy={sending || undefined}
              aria-label={sending ? t("发送中") : t("发送")}
              className="chat-composer__send w-7 px-0"
              disabled={disabled || sending || !hasDraftContent || attachmentBlocksSend || !canSendAttachments}
              leadingIcon={<ArrowUp aria-hidden="true" size={14} />}
              size="dense"
              type="submit"
              variant={hasDraft ? "solid" : "quiet"}
            />
          )}
        </div>
      </div>
    </form>
  );
}
