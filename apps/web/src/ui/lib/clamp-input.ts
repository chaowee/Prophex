/** 把输入框里的原始字符串夹进后端接受的区间；空白或非数统一回落 fallback。 */
export function clampInput(rawValue: string, limit: { min: number; max: number; fallback: number }) {
  if (rawValue.trim() === "") return limit.fallback;
  const value = Number(rawValue);
  return Number.isFinite(value) ? Math.max(limit.min, Math.min(limit.max, value)) : limit.fallback;
}
