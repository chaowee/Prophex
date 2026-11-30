import { messageFactId, type ErrorFact, type MessageFact } from "@/ui/lib/gateway-client";

/**
 * 画布瞬态通知槽的合并与语气判定。
 *
 * 常驻市场状态与阻断指引统一归顶栏 `WorkspaceMarketToolbar` 承担，窗口缺口统一归控制栏
 * `ChartGapTrigger` 胶囊折叠呈现；画布内通知槽只保留「这一次显式取数失败」与「图层工作区通知」，
 * 避免常驻信息长期压盖副图与右轴刻度。
 */
type WorkspaceNotice = { message: MessageFact; tone: "error" | "info" };

export function resolveWorkspaceNotice(parts: {
  chartRefreshMessage?: ErrorFact | null;
  chartAssetNotice?: { message: ErrorFact; tone: "error" | "info" } | null;
}): WorkspaceNotice | null {
  const { chartRefreshMessage, chartAssetNotice } = parts;
  const assetMessage = chartAssetNotice?.message ?? null;
  const tone: WorkspaceNotice["tone"] = chartRefreshMessage || chartAssetNotice?.tone === "error" ? "error" : "info";
  const also = (primary: MessageFact, extra: MessageFact): ErrorFact => ({
    kind: "key",
    zh: "{primary} 另外，{extra}",
    params: { primary, extra },
  });
  const items: MessageFact[] = [];
  for (const candidate of [chartRefreshMessage, assetMessage]) {
    if (!candidate) continue;
    if (items.some((existing) => messageFactId(existing) === messageFactId(candidate))) continue;
    items.push(candidate);
  }
  const message = items.reduce<MessageFact | null>((acc, item) => (acc === null ? item : also(acc, item)), null);
  return message === null ? null : { message, tone };
}
