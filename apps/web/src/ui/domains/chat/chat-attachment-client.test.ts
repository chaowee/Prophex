import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChatAttachmentUploadError, loadChatAttachmentUrl, uploadChatAttachment } from "./chat-attachment-client";

const ATTACHMENT = {
  attachment_id: "att_1",
  mime: "image/png",
  width: 640,
  height: 480,
  bytes: 3,
  name: "kline.png",
};

describe("chat attachment client", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uploads the original file with the filename and token headers", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ data: ATTACHMENT }), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const file = new File(["png"], "K线.png", { type: "image/png" });

    const uploaded = await uploadChatAttachment("chat_1", file);

    expect(uploaded).toEqual(ATTACHMENT);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/api/v1/chat/sessions/chat_1/attachments");
    expect(init.method).toBe("POST");
    expect(init.body).toBe(file);
    const headers = init.headers as Record<string, string>;
    expect(headers["Content-Type"]).toBe("image/png");
    expect(headers["X-Prophex-Filename"]).toBe(encodeURIComponent("K线.png"));
  });

  it("keeps the gateway's Chinese upload refusal", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ error: "model_does_not_support_images", message: "当前模型不能读图。" }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const failure = uploadChatAttachment("chat_1", new File(["x"], "a.png", { type: "image/png" }));

    await expect(failure).rejects.toBeInstanceOf(ChatAttachmentUploadError);
    await expect(failure).rejects.toThrow("当前模型不能读图。");
  });

  it("turns a preflight/network TypeError into an actionable Chinese message", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    const failure = uploadChatAttachment("chat_1", new File(["x"], "a.png", { type: "image/png" }));

    await expect(failure).rejects.toBeInstanceOf(ChatAttachmentUploadError);
    await expect(failure).rejects.toThrow("网关不可达或跨源请求被拒绝");
  });

  it("does not leak the browser's fetch error when reading a historical image", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(loadChatAttachmentUrl("att_missing")).rejects.toThrow("图片读取失败：网关不可达");
  });
});
