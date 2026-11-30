import { describe, expect, it } from "vitest";

import { CHAT_SESSION_ID_PATTERN, createDraftSessionId } from "./chat-session-id";

describe("createDraftSessionId", () => {
  it("uses the gateway's session id shape", () => {
    const id = createDraftSessionId();
    expect(id).toMatch(CHAT_SESSION_ID_PATTERN);
  });

  it("produces distinct ids", () => {
    const ids = new Set(Array.from({ length: 100 }, () => createDraftSessionId()));
    expect(ids.size).toBe(100);
  });
});
