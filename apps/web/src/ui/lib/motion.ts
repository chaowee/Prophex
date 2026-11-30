/**
 * 动效运行时助手。WAAPI 无法直接读取 CSS 令牌的单位：
 * 生产构建的 CSS 压缩器会把 `420ms` 规格化成 `.42s`——必须按单位解析为毫秒。
 */

/** 令牌时长值（`420ms` / `.42s` / `0.42s`）→ 毫秒数；解析不出返回 0，由调用方回退。 */
export function parseMotionDuration(value: string): number {
  const match = /([\d.]+)(m?s)/.exec(value.trim());
  if (!match) return 0;
  return match[2] === "s" ? Number(match[1]) * 1000 : Number(match[1]);
}

/** 用户偏好减少动效（纪律①）：WAAPI 侧的统一判断；CSS 侧由全局降级媒体查询承担。 */
export function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}

/** 读取元素上某个动效时长令牌，解析不出时用调用方的 fallback。 */
export function motionDurationMs(element: Element | null, token: string, fallback: number): number {
  if (element === null) return fallback;
  return parseMotionDuration(getComputedStyle(element).getPropertyValue(token)) || fallback;
}
