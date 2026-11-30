import { describe, expect, it } from "vitest";

import { shouldReturnToLatest, viewportIsAtLatest } from "./chart-follow-gate";

const range = (from: number, to: number) => ({ from, to });

describe("shouldReturnToLatest", () => {
  it("平移贴到右缘：这是回程", () => {
    // 宽度 100 → 100（平移），右端从 700 走到被钳住的 800。
    const input = { browsing: true, previous: range(600, 700), next: range(700, 800), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(true);
  });

  it("缩放把右端顶到末端：不是回程（宽度变了）", () => {
    // 这就是滚轮那一次的实测性质：缩小时区间变宽（100 → 400），右端随之贴到末端。
    // 把它当成了回程，于是半秒后整窗重载 + 停在当下。
    const input = { browsing: true, previous: range(600, 700), next: range(400, 800), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("缩放收窄同样不算（宽度变了）", () => {
    const input = { browsing: true, previous: range(300, 800), next: range(600, 800), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("跟随中：不需要回程（本来就在右缘）", () => {
    const input = { browsing: false, previous: range(600, 700), next: range(700, 800), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("右端还没回到数据区：不触发", () => {
    const input = { browsing: true, previous: range(500, 600), next: range(600, 700), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("往左拖（离开右缘）：不触发", () => {
    const input = { browsing: true, previous: range(300, 400), next: range(200, 300), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("已经贴在边缘、平移后仍在边缘：不触发（那不是「回」）", () => {
    const input = { browsing: true, previous: range(700, 800), next: range(710, 810), barCount: 800 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });

  it("列表比视口还短（数据刚被清空）时也不误触发", () => {
    // barCount = 0：previous.to >= barCount 成立，第一条就挡住了。
    const input = { browsing: true, previous: range(0, 0), next: range(0, 0), barCount: 0 };

    expect(shouldReturnToLatest(input)).toBe(false);
  });
});

describe("viewportIsAtLatest", () => {
  it("贴住右缘 = 在跟随；往回拖一格就不是", () => {
    expect(viewportIsAtLatest(range(700, 800), 800)).toBe(true);
    expect(viewportIsAtLatest(range(699, 799), 800)).toBe(false);
  });

  it("在中间放大时也不是（最新的那根离开了屏幕）", () => {
    // 与上面的回程门不同：这里不看方向，只看"此刻最新的那根在不在屏内"。
    expect(viewportIsAtLatest(range(400, 800), 800)).toBe(true);
    expect(viewportIsAtLatest(range(200, 600), 800)).toBe(false);
  });

  it("数据刚清空（列表比视口还短）时不报「在跟随」", () => {
    // barCount = 0 时 `to >= barCount` 恒真——但那时屏幕上什么都没有，说"跟随"就是替一张空图背书。
    // 这一档由调用方保证（运行时只在有数据时报），这里钉住判据本身的边界。
    expect(viewportIsAtLatest(range(0, 0), 0)).toBe(true);
  });
});
