import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { ChatComposer } from "./ChatComposer";
import type { ChatDraftAttachment } from "./chat-draft-types";

function attachment(status: ChatDraftAttachment["status"] = "ready"): ChatDraftAttachment {
  return {
    localId: "attachment_1",
    file: new File(["x"], "kline.png", { type: "image/png" }),
    previewUrl: "blob:kline",
    attachment:
      status === "ready"
        ? {
            attachment_id: "att_1",
            mime: "image/png",
            width: 640,
            height: 480,
            bytes: 1024,
            name: "kline.png",
          }
        : null,
    status,
    error: status === "error" ? "上传失败" : null,
  };
}

function Harness({
  initial = "",
  onSend,
  isStreaming = false,
  attachments = [],
  attachmentsEnabled = true,
  canRetryFailed = true,
  onAddAttachments = vi.fn(),
  onRetryFailedAttachments = vi.fn(),
}: {
  initial?: string;
  onSend: (content: string, referencedReportIds: string[]) => Promise<void>;
  isStreaming?: boolean;
  attachments?: ChatDraftAttachment[];
  attachmentsEnabled?: boolean;
  canRetryFailed?: boolean;
  onAddAttachments?: (files: File[]) => void;
  onRetryFailedAttachments?: () => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <ChatComposer
      actions={{
        onValueChange: setValue,
        onAddAttachments,
        onRemoveAttachment: vi.fn(),
        onRetryFailedAttachments,
        onRemoveReference: vi.fn(),
        onSend,
        onSessionModelChange: vi.fn(),
        onSessionWebEnabledChange: vi.fn(),
        onStop: vi.fn(),
        onToggleReferencePicker: vi.fn(),
      }}
      draft={{
        value,
        pendingReferences: ["rpt_a"],
        attachments,
        attachmentError: null,
        attachmentHint: attachmentsEnabled ? null : "当前模型不能读图",
        attachmentsEnabled,
        canRetryFailed,
        context: null,
      }}
      session={{
        availableModels: ["deepseek-flash"],
        visionModels: ["deepseek-flash"],
        sessionModel: "deepseek-flash",
        sessionWebEnabled: false,
        reports: [],
        referencedReports: { rpt_a: "BTC 日报" },
        referencePickerOpen: false,
      }}
      status={{ disabled: false, isStreaming, isStopping: false }}
    />
  );
}

function chatInput(): HTMLTextAreaElement {
  return screen.getByLabelText("聊天输入") as HTMLTextAreaElement;
}

describe("ChatComposer", () => {
  it("sends the trimmed draft and pending references on Enter", async () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="  你好  " onSend={onSend} />);

    const notPrevented = fireEvent.keyDown(chatInput(), { key: "Enter" });

    expect(notPrevented).toBe(false);
    await waitFor(() => expect(onSend).toHaveBeenCalledWith("你好", ["rpt_a"]));
  });

  it("leaves Shift+Enter to the textarea as a line break", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} />);

    const notPrevented = fireEvent.keyDown(chatInput(), { key: "Enter", shiftKey: true });

    expect(notPrevented).toBe(true);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("does not send the Enter that commits an IME composition", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} />);

    fireEvent.keyDown(chatInput(), { key: "Enter", isComposing: true });

    expect(onSend).not.toHaveBeenCalled();
  });

  it("does not send an Enter carrying the legacy IME keyCode 229", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} />);
    const input = chatInput();
    const event = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
    Object.defineProperty(event, "keyCode", { value: 229 });

    input.dispatchEvent(event);

    expect(onSend).not.toHaveBeenCalled();
  });

  it("does not machine-gun a held Enter", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} />);

    const notPrevented = fireEvent.keyDown(chatInput(), { key: "Enter", repeat: true });

    expect(notPrevented).toBe(false);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("keeps the draft editable while streaming but does not send on Enter", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} isStreaming />);
    const input = chatInput();

    expect(input.disabled).toBe(false);
    fireEvent.change(input, { target: { value: "你好，再问" } });
    const notPrevented = fireEvent.keyDown(input, { key: "Enter" });

    expect(notPrevented).toBe(true);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("does not send the Enter immediately after compositionend", () => {
    const onSend = vi.fn(async () => undefined);
    const now = vi.spyOn(Date, "now").mockReturnValue(1_000);
    try {
      render(<Harness initial="你好" onSend={onSend} />);
      const input = chatInput();
      fireEvent.compositionEnd(input);
      now.mockReturnValue(1_005);
      fireEvent.keyDown(input, { key: "Enter" });
      expect(onSend).not.toHaveBeenCalled();
    } finally {
      now.mockRestore();
    }
  });

  it("does not send an empty or whitespace-only draft", () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="   " onSend={onSend} />);

    const notPrevented = fireEvent.keyDown(chatInput(), { key: "Enter" });

    expect(notPrevented).toBe(false);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("sends with Ctrl+Enter and leaves Alt+Enter to the textarea", async () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="你好" onSend={onSend} />);

    const altNotPrevented = fireEvent.keyDown(chatInput(), { key: "Enter", altKey: true });
    expect(altNotPrevented).toBe(true);
    expect(onSend).not.toHaveBeenCalled();

    fireEvent.keyDown(chatInput(), { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(onSend).toHaveBeenCalledWith("你好", ["rpt_a"]));
  });

  it("sends an image-only draft", async () => {
    const onSend = vi.fn(async () => undefined);
    render(<Harness initial="" attachments={[attachment()]} onSend={onSend} />);

    fireEvent.keyDown(chatInput(), { key: "Enter" });

    await waitFor(() => expect(onSend).toHaveBeenCalledWith("", ["rpt_a"]));
  });

  it("pastes screenshot files into the attachment rail", () => {
    const onAddAttachments = vi.fn();
    render(<Harness initial="看图" onSend={vi.fn(async () => undefined)} onAddAttachments={onAddAttachments} />);
    const file = new File(["x"], "shot.png", { type: "image/png" });

    fireEvent.paste(chatInput(), { clipboardData: { files: [file] } });

    expect(onAddAttachments).toHaveBeenCalledWith([file]);
  });

  it("accepts dropped files and blocks send while an upload is in flight", () => {
    const onAddAttachments = vi.fn();
    const onSend = vi.fn(async () => undefined);
    const { container } = render(
      <Harness
        initial="看图"
        attachments={[attachment("uploading")]}
        onAddAttachments={onAddAttachments}
        onSend={onSend}
      />,
    );
    const file = new File(["x"], "drop.png", { type: "image/png" });

    fireEvent.drop(container.querySelector("form")!, { dataTransfer: { files: [file] } });
    expect(onAddAttachments).toHaveBeenCalledWith([file]);
    expect(screen.getByRole("status").textContent).toContain("正在上传 1 张图片");
    expect((screen.getByRole("button", { name: "发送" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("summarizes failed uploads and retries all when a session can accept them", () => {
    const onRetryFailedAttachments = vi.fn();
    render(
      <Harness
        initial="看图"
        attachments={[attachment("error")]}
        onRetryFailedAttachments={onRetryFailedAttachments}
        onSend={vi.fn(async () => undefined)}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("1 张图片未上传");
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(onRetryFailedAttachments).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("button", { name: "发送" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getByRole("button", { name: "移除 kline.png" })).toBeTruthy();
  });

  it("says a draft will retry on the next send instead of offering a dead retry button", () => {
    render(
      <Harness
        initial="看图"
        attachments={[attachment("error")]}
        canRetryFailed={false}
        onSend={vi.fn(async () => undefined)}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("再次发送时会重试");
    expect(screen.queryByRole("button", { name: "重试" })).toBeNull();
  });

  it("disables the attachment entry when the model cannot read images", () => {
    render(<Harness initial="" attachmentsEnabled={false} onSend={vi.fn(async () => undefined)} />);

    expect((screen.getByRole("button", { name: "添加图片" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("当前模型不能读图")).toBeTruthy();
  });

  it("does not send twice while the first send is still in flight", async () => {
    const pending: { release: (() => void) | null } = { release: null };
    const onSend = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          pending.release = resolve;
        }),
    );
    render(<Harness initial="你好" onSend={onSend} />);
    const input = chatInput();

    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(onSend).toHaveBeenCalledTimes(1));
    fireEvent.keyDown(input, { key: "Enter" });

    expect(onSend).toHaveBeenCalledTimes(1);
    pending.release?.();
    await waitFor(() => expect(screen.getByRole("button", { name: "发送" })).toBeTruthy());
  });

  it("renders a readable strategic research label for res_ reference chips", () => {
    render(
      <ChatComposer
        actions={{
          onValueChange: vi.fn(),
          onAddAttachments: vi.fn(),
          onRemoveAttachment: vi.fn(),
          onRetryFailedAttachments: vi.fn(),
          onRemoveReference: vi.fn(),
          onSend: vi.fn(async () => undefined),
          onSessionModelChange: vi.fn(),
          onSessionWebEnabledChange: vi.fn(),
          onStop: vi.fn(),
          onToggleReferencePicker: vi.fn(),
        }}
        draft={{
          value: "",
          pendingReferences: ["res_macro_1"],
          attachments: [],
          attachmentError: null,
          attachmentHint: null,
          attachmentsEnabled: true,
          canRetryFailed: true,
          context: null,
        }}
        session={{
          availableModels: ["deepseek-flash"],
          visionModels: ["deepseek-flash"],
          sessionModel: "deepseek-flash",
          sessionWebEnabled: false,
          reports: [
            {
              report_id: "res_macro_1",
              kind: "strategic_research",
              title: "全维战略：宏观紧缩与真空带",
              symbol: "BTCUSDT",
              status: "completed",
              updated_at: "2026-12-10T01:00:00Z",
            },
          ],
          referencedReports: {},
          referencePickerOpen: false,
        }}
        status={{ disabled: false, isStreaming: false, isStopping: false }}
      />,
    );

    expect(screen.getByText("战略研报 · 全维战略：宏观紧缩与真空带")).toBeTruthy();
  });
});
