import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { NO_SESSION_DRAFT_KEY, useChatDrafts } from "./use-chat-drafts";

describe("useChatDrafts", () => {
  beforeEach(() => {
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: vi.fn(() => "blob:preview"),
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: vi.fn(),
    });
  });

  it("keeps draft text and references isolated per tab key", () => {
    const { result, rerender } = renderHook(({ key }) => useChatDrafts(key), {
      initialProps: { key: "chat_a" as string | null },
    });

    act(() => {
      result.current.setDraft("A 的草稿");
      result.current.addPendingReference("r_a");
    });

    rerender({ key: "chat_b" });
    expect(result.current.draft).toBe("");
    expect(result.current.pendingReferences).toEqual([]);
    act(() => {
      result.current.setDraft("B 的草稿");
    });

    rerender({ key: "chat_a" });
    expect(result.current.draft).toBe("A 的草稿");
    expect(result.current.pendingReferences).toEqual(["r_a"]);
  });

  it("moves the no-tab sentinel entry with both text and references", () => {
    const { result, rerender } = renderHook(({ key }) => useChatDrafts(key), {
      initialProps: { key: null as string | null },
    });

    act(() => {
      result.current.setDraft("还没选页签的草稿");
      result.current.addPendingReference("r_1");
      result.current.moveEntry(NO_SESSION_DRAFT_KEY, "chat_a");
    });

    rerender({ key: "chat_a" });
    expect(result.current.draft).toBe("还没选页签的草稿");
    expect(result.current.pendingReferences).toEqual(["r_1"]);
  });

  it("clears one tab key without touching another", () => {
    const { result, rerender } = renderHook(({ key }) => useChatDrafts(key), {
      initialProps: { key: "chat_a" as string | null },
    });
    act(() => {
      result.current.setDraft("A");
      result.current.addPendingReference("r_a");
    });
    rerender({ key: "chat_b" });
    act(() => {
      result.current.setDraft("B");
    });

    act(() => {
      result.current.clearEntry("chat_a");
    });
    rerender({ key: "chat_a" });
    expect(result.current.draft).toBe("");
    expect(result.current.pendingReferences).toEqual([]);

    rerender({ key: "chat_b" });
    expect(result.current.draft).toBe("B");
  });

  it("keeps local image files per tab and revokes previews when cleared", () => {
    const { result, rerender } = renderHook(({ key }) => useChatDrafts(key), {
      initialProps: { key: "chat_a" as string | null },
    });
    const file = new File(["x"], "kline.png", { type: "image/png" });

    act(() => {
      result.current.addAttachments([file]);
    });
    expect(result.current.attachments).toHaveLength(1);
    expect(result.current.attachments[0]?.status).toBe("local");

    rerender({ key: "chat_b" });
    expect(result.current.attachments).toEqual([]);

    rerender({ key: "chat_a" });
    expect(result.current.attachments[0]?.file).toBe(file);
    act(() => {
      result.current.clearEntry("chat_a");
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview");
    expect(result.current.attachments).toEqual([]);
  });

  it("resets uploaded attachment metadata back to local without revoking its preview URL", () => {
    const { result } = renderHook(() => useChatDrafts("chat_draft"));
    const file = new File(["img"], "shot.png", { type: "image/png" });

    let addedId = "";
    act(() => {
      const created = result.current.addAttachments([file]);
      addedId = created[0]?.localId ?? "";
      result.current.updateAttachment(addedId, {
        status: "ready",
        attachment: {
          attachment_id: "att_old",
          mime: "image/png",
          width: 10,
          height: 10,
          bytes: 3,
          name: "shot.png",
        },
      });
    });
    expect(result.current.attachments[0]?.attachment?.attachment_id).toBe("att_old");

    act(() => {
      result.current.resetUploadedAttachments("chat_draft");
    });
    expect(result.current.attachments[0]).toMatchObject({
      localId: addedId,
      file,
      previewUrl: "blob:preview",
      attachment: null,
      status: "local",
      error: null,
    });
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  });
});
