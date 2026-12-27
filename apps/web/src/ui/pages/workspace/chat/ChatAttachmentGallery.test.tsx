import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatAttachmentGallery } from "./ChatAttachmentGallery";
import type { ChatAttachmentModel } from "@/generated/gateway-response-contracts";

const loadUrl = vi.hoisted(() => vi.fn());

vi.mock("@/ui/domains/chat/chat-attachment-client", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/ui/domains/chat/chat-attachment-client")>();
  return { ...original, loadChatAttachmentUrl: loadUrl };
});

const ATTACHMENT: ChatAttachmentModel = {
  attachment_id: "att_1",
  mime: "image/png",
  width: 640,
  height: 480,
  bytes: 2048,
  name: "kline.png",
};

describe("ChatAttachmentGallery", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    loadUrl.mockResolvedValue("blob:kline");
  });

  it("loads the authenticated blob and opens it in a modal", async () => {
    render(<ChatAttachmentGallery attachments={[ATTACHMENT]} />);

    const thumb = screen.getByRole("button", { name: "查看图片 kline.png" });
    await waitFor(() => expect(thumb.querySelector("img")?.getAttribute("src")).toBe("blob:kline"));

    await act(async () => {
      fireEvent.click(thumb);
    });

    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getAllByAltText("kline.png").length).toBeGreaterThan(0);
    expect(screen.getByText("640 × 480 · 2 KB")).toBeTruthy();
  });

  it("says the image failed to load instead of showing a broken thumbnail", async () => {
    loadUrl.mockRejectedValue(new Error("boom"));
    render(<ChatAttachmentGallery attachments={[ATTACHMENT]} />);

    await waitFor(() => expect(screen.getAllByText("图片读取失败").length).toBeGreaterThan(0));
    fireEvent.click(screen.getByRole("button", { name: "查看图片 kline.png" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "重试" })).toBeTruthy());
  });
});
