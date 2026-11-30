import { describe, expect, it } from "vitest";

import { resolveAnnotationPosition } from "./annotation-position";

describe("resolveAnnotationPosition", () => {
  it("prefers the anchor lower-right when there is room", () => {
    expect(
      resolveAnnotationPosition({
        anchor: { x: 100, y: 120 },
        editor: { width: 180, height: 64 },
        stage: { width: 900, height: 500 },
        bottomReserved: 16,
      }),
    ).toEqual({ left: 108, top: 128 });
  });

  it("flips away from the right edge and reserved feedback area", () => {
    expect(
      resolveAnnotationPosition({
        anchor: { x: 850, y: 455 },
        editor: { width: 180, height: 64 },
        stage: { width: 900, height: 500 },
        bottomReserved: 54,
      }),
    ).toEqual({ left: 662, top: 374 });
  });

  it("keeps the editor inside a short stage", () => {
    // 不传 `leftReserved`：默认值就是真实布局里那个值（0，工具轨在画布外面）。
    const position = resolveAnnotationPosition({
      anchor: { x: 20, y: 30 },
      editor: { width: 220, height: 90 },
      stage: { width: 420, height: 150 },
      bottomReserved: 42,
    });
    expect(position.left).toBeGreaterThanOrEqual(8);
    expect(position.top).toBeGreaterThanOrEqual(8);
    expect(position.top).toBeLessThanOrEqual(10);
  });
});
