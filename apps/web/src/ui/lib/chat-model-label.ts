import { tWarn } from "@/ui/lib/i18n/ui-language";

/**
 * 模型下拉的标签。网关没报告视觉能力清单时只说模型名——"没问到"不能被
 * 渲染成"仅文本"，那是把未知当成结论。
 */
export function chatModelLabel(model: string, visionModels: string[]): string {
  if (visionModels.length === 0) return model;
  return tWarn("{model} · {capability}", {
    model,
    capability: visionModels.includes(model) ? tWarn("可读图") : tWarn("仅文本"),
  });
}
