import { describe, expect, it } from "vitest";

import { MAX_CHAT_ATTACHMENTS, MAX_CHAT_ATTACHMENT_BYTES, MAX_CHAT_ATTACHMENTS_TOTAL_BYTES } from "./chat-client";
import { validateAttachmentFiles } from "./chat-attachment-files";

function file(name: string, type = "image/png", size = 1024): File {
  const created = new File(["x"], name, { type });
  Object.defineProperty(created, "size", { value: size });
  return created;
}

describe("validateAttachmentFiles", () => {
  it("accepts PNG/JPEG/WebP under the per-file and total budgets", () => {
    expect(
      validateAttachmentFiles([file("a.png"), file("b.jpg", "image/jpeg"), file("c.webp", "image/webp")], []),
    ).toBeNull();
  });

  it("rejects formats the server does not read", () => {
    expect(validateAttachmentFiles([file("a.gif", "image/gif")], [])).toContain("只支持");
    expect(validateAttachmentFiles([file("a.heic", "image/heic")], [])).toContain("只支持");
  });

  it("rejects more than four images", () => {
    const existing = Array.from({ length: MAX_CHAT_ATTACHMENTS }, (_, index) => file(`${index}.png`));
    expect(validateAttachmentFiles([file("five.png")], existing)).toContain(`最多 ${MAX_CHAT_ATTACHMENTS} 张`);
  });

  it("rejects an image over 8 MB and a batch over 20 MB", () => {
    expect(validateAttachmentFiles([file("huge.png", "image/png", MAX_CHAT_ATTACHMENT_BYTES + 1)], [])).toContain(
      "超过",
    );
    expect(
      validateAttachmentFiles(
        [
          file("a.png", "image/png", 7 * 1024 * 1024),
          file("b.png", "image/png", 7 * 1024 * 1024),
          file("c.png", "image/png", 7 * 1024 * 1024),
        ],
        [],
      ),
    ).toContain(`${MAX_CHAT_ATTACHMENTS_TOTAL_BYTES / (1024 * 1024)} MB`);
  });
});
