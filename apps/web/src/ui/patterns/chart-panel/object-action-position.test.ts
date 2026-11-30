import { describe, expect, it } from "vitest";

import { resolveAssetActionPosition } from "./object-action-position";

const bounds = { width: 800, height: 600 };
const toolbar = { width: 120, height: 40 };

describe("resolveObjectActionPosition", () => {
  it("uses the preferred top-right position when it is available", () => {
    expect(resolveAssetActionPosition({ anchor: { x: 400, y: 300 }, toolbar, bounds })).toEqual({
      left: 412,
      top: 248,
    });
  });

  it("flips away from a blocked feedback or menu surface", () => {
    expect(
      resolveAssetActionPosition({
        anchor: { x: 400, y: 300 },
        toolbar,
        bounds,
        blocked: [{ left: 400, top: 240, width: 160, height: 80 }],
      }),
    ).toEqual({ left: 268, top: 248 });
  });

  it("uses the anchor-relative preferred position when everything is blocked", () => {
    // 全被挡住时没有"对"的位置：退回首选（离交互点最近），而不是跳到另一个角落后看起来像抖动。
    expect(
      resolveAssetActionPosition({
        anchor: { x: 400, y: 300 },
        toolbar,
        bounds,
        blocked: [{ left: 0, top: 0, width: 800, height: 600 }],
      }),
    ).toEqual({ left: 412, top: 248 });
  });

  it("falls back to a corner that clears the feedback band", () => {
    // 锚点周围四条 + 右上角都被挡住（反馈条就钉在右上角）：兜底必须继续避让，落到右下角。
    expect(
      resolveAssetActionPosition({
        anchor: { x: 400, y: 300 },
        toolbar,
        bounds,
        blocked: [
          { left: 200, top: 240, width: 400, height: 100 },
          { left: 200, top: 300, width: 400, height: 80 },
          { left: 640, top: 0, width: 160, height: 60 },
        ],
      }),
    ).toEqual({ left: 668, top: 548 });
  });

  it("keeps the top-right corner when there is no anchor and it is free", () => {
    expect(resolveAssetActionPosition({ anchor: null, toolbar, bounds })).toEqual({ left: 668, top: 12 });
  });
});
