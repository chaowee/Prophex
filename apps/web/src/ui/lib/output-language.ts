import type { OutputLanguage } from "@/generated/gateway-contracts";

/**
 * 归一化语言值。网关接受 `en` / `EN-US` 这类前缀写法（`normalize_output_language`），
 * 前端必须用同一把尺；否则设置里存了 `en` 时网关出英文、界面仍回中文。
 */
export function normalizeOutputLanguage(value: string | null | undefined): OutputLanguage {
  const normalized = String(value ?? "")
    .trim()
    .toLowerCase();
  return normalized.startsWith("en") ? "en-US" : "zh-CN";
}
