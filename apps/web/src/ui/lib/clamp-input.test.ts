import { describe, expect, it } from "vitest";

import { clampInput } from "./clamp-input";

const BOUNDS = { min: 10, max: 300, fallback: 60 };

describe("clampInput", () => {
  it("falls back to the configured default when the input is empty or whitespace", () => {
    expect(clampInput("", BOUNDS)).toBe(60);
    expect(clampInput("   ", BOUNDS)).toBe(60);
  });

  it("falls back to the configured default when the input is non-numeric or non-finite", () => {
    expect(clampInput("abc", BOUNDS)).toBe(60);
    expect(clampInput("Infinity", BOUNDS)).toBe(60);
    expect(clampInput("NaN", BOUNDS)).toBe(60);
  });

  it("clamps numeric inputs into the inclusive min and max bounds", () => {
    expect(clampInput("0", BOUNDS)).toBe(10);
    expect(clampInput("5", BOUNDS)).toBe(10);
    expect(clampInput("120", BOUNDS)).toBe(120);
    expect(clampInput("999", BOUNDS)).toBe(300);
  });
});
