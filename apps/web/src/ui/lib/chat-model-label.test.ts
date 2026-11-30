import { describe, expect, it } from "vitest";

import { chatModelLabel } from "./chat-model-label";

describe("chatModelLabel", () => {
  it("marks vision and text-only models when the gateway reports the capability list", () => {
    expect(chatModelLabel("deepseek-flash", ["deepseek-flash"])).toBe("deepseek-flash · 可读图");
    expect(chatModelLabel("deepseek-v4-pro", ["deepseek-flash"])).toBe("deepseek-v4-pro · 仅文本");
  });

  it("leaves labels plain when the gateway did not report the list", () => {
    expect(chatModelLabel("deepseek-v4-pro", [])).toBe("deepseek-v4-pro");
  });
});
