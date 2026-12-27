import type { ErrorFact } from "@/ui/lib/gateway-client";

// 没有 "success"：一次成功的动作不需要被宣布，那类通知已被删除（见 use-chart-panel-feedback.ts）。
// 语气只表达"需要你注意什么"——错误、警告、信息、进度。
export type ChartFeedbackTone = "error" | "warning" | "info" | "progress";

type ChartFeedbackPlacement = "top" | "bottom";

type ChartFeedbackAction = {
  label: string;
  onClick: () => void;
  /** 这一下正在飞（`重试保存` / `重试建议操作`）：按钮据此置灰并把文案换成"…中"，否则点一下
   * 那句话就消失、失败时几秒后原样回来——读起来与"没点过"一样。 */
  busy?: boolean;
};

export type ChartFeedbackItem = {
  id: string;
  /** 词典键、已组装的句子或错误事实：渲染层经 `formatErrorFact` 组装一次。 */
  message: string | ErrorFact;
  tone: ChartFeedbackTone;
  priority: number;
  placement: ChartFeedbackPlacement;
  action?: ChartFeedbackAction;
  dismissAfterMs?: number;
  announce?: "polite" | "assertive" | false;
};

export type ChartFeedbackModel = {
  items: ChartFeedbackItem[];
  primary: ChartFeedbackItem | null;
  hiddenCount: number;
};

/** 事实永远有内容；只有空字符串键才需要被丢掉。 */
function hasMessage(item: ChartFeedbackItem): boolean {
  return typeof item.message === "string" ? item.message.trim().length > 0 : true;
}

export function selectChartFeedback(items: readonly ChartFeedbackItem[]): ChartFeedbackModel {
  const uniqueItems = Array.from(new Map(items.filter(hasMessage).map((item) => [item.id, item])).values()).sort(
    (left, right) => right.priority - left.priority,
  );

  return {
    items: uniqueItems,
    primary: uniqueItems[0] ?? null,
    hiddenCount: Math.max(0, uniqueItems.length - 1),
  };
}
