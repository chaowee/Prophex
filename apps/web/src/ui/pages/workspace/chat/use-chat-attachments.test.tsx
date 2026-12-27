import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatAttachmentUploadError } from "@/ui/domains/chat/chat-attachment-client";
import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";
import { useChatAttachments } from "./use-chat-attachments";
import type { ChatDraftAttachment } from "./chat-draft-types";

const uploadMock = vi.hoisted(() => vi.fn());

vi.mock("@/ui/domains/chat/chat-attachment-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/domains/chat/chat-attachment-client")>();
  return { ...original, uploadChatAttachment: uploadMock };
});

const UPLOADED: ChatAttachmentModel = {
  attachment_id: "att_1",
  mime: "image/png",
  width: 640,
  height: 480,
  bytes: 3,
  name: "kline.png",
};

function entry(status: ChatDraftAttachment["status"] = "local"): ChatDraftAttachment {
  return {
    localId: "attachment_1",
    file: new File(["png"], "kline.png", { type: "image/png" }),
    previewUrl: "blob:kline",
    attachment: status === "ready" ? UPLOADED : null,
    status,
    error: status === "error" ? "图片没有上传。" : null,
  };
}

function params(overrides: Record<string, unknown> = {}) {
  const current = entry();
  const addAttachments = vi.fn(() => [current]);
  const updateAttachment = vi.fn();
  return {
    activeTabId: "chat_1",
    isDraft: false,
    activeSessionId: "chat_1",
    sessionModel: "deepseek-flash",
    defaultModel: "deepseek-flash",
    availableModels: ["deepseek-flash", "deepseek-v4-pro"],
    visionModels: ["deepseek-flash"],
    attachments: [current],
    addAttachments,
    updateAttachment,
    removeAttachment: vi.fn(),
    ...overrides,
    __addAttachments: addAttachments,
    __updateAttachment: updateAttachment,
  };
}

describe("useChatAttachments", () => {
  beforeEach(() => {
    uploadMock.mockReset();
  });

  it("uploads immediately on an existing session and writes back to the origin tab", async () => {
    uploadMock.mockResolvedValue(UPLOADED);
    const input = params();
    const { result } = renderHook(() => useChatAttachments(input));

    act(() => {
      result.current.handleAddFiles([entry().file]);
    });

    await waitFor(() => expect(uploadMock).toHaveBeenCalledTimes(1));
    const update = input.__updateAttachment;
    expect(update).toHaveBeenCalledWith("attachment_1", { status: "uploading", error: null }, "chat_1");
    await waitFor(() =>
      expect(update).toHaveBeenCalledWith(
        "attachment_1",
        { status: "ready", attachment: UPLOADED, error: null },
        "chat_1",
      ),
    );
  });

  it("defers upload on a draft tab until the send prepares attachments", async () => {
    uploadMock.mockResolvedValue(UPLOADED);
    const input = params({ isDraft: true, activeSessionId: null });
    const { result } = renderHook(() => useChatAttachments(input));

    act(() => {
      result.current.handleAddFiles([entry().file]);
    });
    expect(uploadMock).not.toHaveBeenCalled();

    await act(async () => {
      const prepared = await result.current.prepareAttachments("chat_new");
      expect(prepared).toEqual([UPLOADED]);
    });
    expect(uploadMock).toHaveBeenCalledTimes(1);
  });

  it("retries an errored attachment when the user sends again", async () => {
    uploadMock.mockRejectedValueOnce(new ChatAttachmentUploadError("图片没有上传：网关不可达或跨源请求被拒绝。"));
    uploadMock.mockResolvedValueOnce(UPLOADED);
    const errored = entry("error");
    const input = params({ attachments: [errored] });
    const { result } = renderHook(() => useChatAttachments(input));

    await act(async () => {
      await expect(result.current.prepareAttachments("chat_1")).rejects.toThrow("网关不可达");
    });
    await act(async () => {
      const prepared = await result.current.prepareAttachments("chat_1");
      expect(prepared).toEqual([UPLOADED]);
    });

    expect(uploadMock).toHaveBeenCalledTimes(2);
  });

  it("retries every failed attachment when a real session can accept them", async () => {
    uploadMock.mockResolvedValue(UPLOADED);
    const input = params({ attachments: [entry("error")] });
    const { result } = renderHook(() => useChatAttachments(input));
    expect(result.current.canRetryFailed).toBe(true);

    await act(async () => {
      await result.current.retryFailed();
    });

    expect(uploadMock).toHaveBeenCalledTimes(1);
  });

  it("closes the picker when the session model is not in /models", () => {
    const input = params({ availableModels: ["deepseek-v4-pro"] });
    const { result } = renderHook(() => useChatAttachments(input));

    expect(result.current.canAttach).toBe(false);
    expect(result.current.attachmentHint).toContain("未在 /models 返回");
  });

  it("keeps the capability hint explicit when the gateway has no vision list", () => {
    const input = params({ visionModels: [] });
    const { result } = renderHook(() => useChatAttachments(input));

    expect(result.current.canAttach).toBe(false);
    expect(result.current.attachmentHint).toContain("没有报告图片能力");
  });
});
