import { useMemo } from "react";

import { messageFactId, type ErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { translate, useUiLanguage, zhKey } from "@/ui/lib/i18n/ui-language";
import { selectChartFeedback, type ChartFeedbackItem, type ChartFeedbackTone } from "./chart-feedback";
import { chartToolLabel } from "./chart-labels";
import { TOOL_DRAWING_INSTRUCTIONS } from "./chart-panel-runtime";
import { TOOL_STEP_INSTRUCTIONS } from "./chart-tool-meta";
import type { ChartStatusTone } from "./chart-utils";
import type { ChartTool } from "./chart-panel-view-types";
import type { ChartAssetSaveState } from "./chart-types";

const INFO_ACTION_KEYS = new Set<string>([
  zhKey("已移除图层"),
  zhKey("已复制图层"),
  zhKey("图层已锁定"),
  zhKey("图层已解锁"),
  zhKey("图层已更新"),
  zhKey("已清空画布"),
  zhKey("已退出批量选择。"),
  zhKey("已设防图层触价提醒"),
  zhKey("已取消图层触价提醒"),
]);

function classifyActionFeedback(message: MessageFact): {
  tone: ChartFeedbackTone;
  dismissAfterMs: number | undefined;
} {
  if (typeof message === "object" && message.kind === "gateway") {
    return { tone: "error", dismissAfterMs: undefined };
  }
  if (typeof message === "object" && message.kind === "key" && INFO_ACTION_KEYS.has(message.zh)) {
    return { tone: "info", dismissAfterMs: 3_000 };
  }
  return { tone: "warning", dismissAfterMs: 3_000 };
}

/** 动作类一次性通知的 id：到期回调要靠它认出"是我这条"，所以只在这里拼一次。 */
export function actionFeedbackId(message: MessageFact): string {
  // 事实按内容取 id：同一句话两次渲染拿到同一个 id，一次性通知的到期只收自己。
  return `action:${messageFactId(message)}`;
}

type Options = {
  activeTool: ChartTool | null;
  drawingStep: number;
  indicatorError: string | null;
  isLoadingHistory: boolean;
  isLoadingLevels: boolean;
  lockedSkipMessage: MessageFact | null;
  modeBadgeLabel: string;
  modeBadgeTone: ChartStatusTone;
  noticeMessage: MessageFact | null;
  /** 通知条那半的语气：失败句必须压过状态句，否则它会被顶进 `+N`。 */
  noticeTone?: "error" | "info";
  /** 绘制中那条提示上的「取消」：Esc 也能取消，但不能让鼠标用户没有出路。 */
  onCancelDrawing?: () => void;
  onRetrySave?: () => void;
  recoveredMessage: string | null;
  /** 每个图层各自的保存状态：真在保存的那几条由它数出来。 */
  assetSaveStates?: Record<string, ChartAssetSaveState>;
  /** 「重试保存」这一下在飞：按钮据此置灰换文案。 */
  retryingSave?: boolean;
  saveError: ErrorFact | null;
  /** 指标预热缺口（需要的根数 − 实际拿到的根数）；>0 表示这段历史不足、预热必然不全。 */
  warmupShortfall: number;
  /** 滚动提示：加载更早数据只靠拖动/滚动、没有按钮入口，可发现性由这条提示补上，每个图表上下文提示一次。 */
  showScrollHint: boolean;
};

/**
 * 状态徽章那一格 → 反馈条目语气，**穷尽**（少一档就编译不过）。
 * `error` 必须落到 `error`：若落到 `progress`，"行情源不可用"会用中性色显示、并以 polite 播报
 * （见 `ChartFeedbackLayer` 里 `tone === "error" → assertive` 那条默认），故障被说成一条进度。
 * `accent` 是一切正常，那就不占反馈条。
 */
const STREAM_FEEDBACK_TONE_BY_BADGE: Record<ChartStatusTone, ChartFeedbackTone | null> = {
  accent: null,
  muted: "progress",
  warning: "warning",
  error: "error",
};

/**
 * 组装画布反馈条目的确定性选择：把各类状态（保存、建议操作、指标、行情流、
 * 绘制进度、通知）映射为带优先级与放置位的反馈项，再交由 selectChartFeedback 排序裁剪。
 */
export function useChartPanelFeedback({
  activeTool,
  drawingStep,
  indicatorError,
  isLoadingHistory,
  isLoadingLevels,
  lockedSkipMessage,
  modeBadgeLabel,
  modeBadgeTone,
  noticeMessage,
  noticeTone = "info",
  onCancelDrawing,
  onRetrySave,
  recoveredMessage,
  retryingSave,
  saveError,
  assetSaveStates = {},
  showScrollHint,
  warmupShortfall,
}: Options) {
  const language = useUiLanguage();
  return useMemo(() => {
    const items: ChartFeedbackItem[] = [];
    if (saveError)
      items.push({
        id: "save-error",
        message: saveError,
        tone: "error",
        priority: 100,
        placement: "bottom",
        action: onRetrySave
          ? { label: translate("重试保存", language), onClick: onRetrySave, busy: retryingSave }
          : undefined,
      });
    // 「保存中」「已保存」不产生任何提示：那是保存过程的回音，不是用户必须知道的结论。
    // 保存失败才要说话（上面那条，带重试出路）。
    if (indicatorError)
      items.push({ id: "indicator-error", message: indicatorError, tone: "error", priority: 95, placement: "bottom" });
    // 「进行中」由保存队列的真实状态说，不与"结果"共用那 3 秒单槽——共用的话保存超过 3 秒
    // 界面就归于沉默。这条跟着真在保存的条数走：落地或失败时它自己消失。
    const savingAssetCount = Object.values(assetSaveStates).filter((state) => state === "saving").length;
    if (savingAssetCount > 0)
      items.push({
        id: "save-in-flight",
        message:
          savingAssetCount > 1
            ? translate("正在保存 {count} 处图层改动…", language, { count: savingAssetCount })
            : translate("正在保存图层改动…", language),
        tone: "progress",
        priority: 85,
        placement: "bottom",
      });
    if (lockedSkipMessage) {
      const classified = classifyActionFeedback(lockedSkipMessage);
      items.push({
        id: actionFeedbackId(lockedSkipMessage),
        message: lockedSkipMessage,
        tone: classified.tone,
        priority: classified.tone === "error" ? 96 : 90,
        placement: "bottom",
        dismissAfterMs: classified.dismissAfterMs,
      });
    }
    if (activeTool)
      items.push({
        id: `drawing:${activeTool}:${drawingStep}`,
        // 逐步指引：第 N 步说这一步要点的那个点（谐波是"点击 C"，形态轮廓是
        // "点击下线第一个触点"）；没有逐步表的工具回落到静态 instruction。
        message: translate("正在绘制：{tool}，第 {step} 步。{instruction}；按 Esc 取消。", language, {
          tool: chartToolLabel(activeTool),
          step: drawingStep,
          instruction: translate(
            TOOL_STEP_INSTRUCTIONS[activeTool]?.[drawingStep - 1] ?? TOOL_DRAWING_INSTRUCTIONS[activeTool],
            language,
          ),
        }),
        tone: "info",
        priority: 80,
        placement: "bottom",
        // 鼠标用户也需要一条出路（Esc 是快捷键，不能是唯一出口）。
        action: onCancelDrawing ? { label: translate("取消绘制", language), onClick: onCancelDrawing } : undefined,
      });
    if (isLoadingLevels)
      items.push({
        id: "levels-loading",
        message: translate("关键位加载中", language),
        tone: "progress",
        priority: 60,
        placement: "top",
      });
    if (isLoadingHistory)
      items.push({
        id: "history-loading",
        message: translate("回补中", language),
        tone: "progress",
        priority: 60,
        placement: "top",
      });
    // 历史不足时预热必然不全：不能让图例只扔一个没有原因的 n/a。新上市合约、或需求量
    // 超出单次取数上限被截断，都会走到这里。
    if (warmupShortfall > 0)
      items.push({
        id: "warmup-shortfall",
        message: translate("该周期历史不足，指标预热不全（还差 {count} 根）", language, {
          count: warmupShortfall,
        }),
        tone: "warning",
        priority: 45,
        placement: "top",
      });
    const streamFeedbackTone = STREAM_FEEDBACK_TONE_BY_BADGE[modeBadgeTone];
    if (streamFeedbackTone)
      items.push({
        id: `stream:${modeBadgeTone}:${modeBadgeLabel}`,
        message: modeBadgeLabel,
        tone: streamFeedbackTone,
        priority: 55,
        placement: "top",
      });
    if (noticeMessage)
      items.push({
        // 事实是对象：直接插值会全部塌成 `[object Object]`，一次性通知的到期判据随之失效。
        id: `notice:${messageFactId(noticeMessage)}`,
        message: noticeMessage,
        tone: noticeTone,
        // 失败那一半压过一切状态：优先级 40 低于行情流徽章 55、"回补中/关键位加载中" 60，
        // 于是"行情更新失败"会被"实时流"顶进 +N——用户看到一句正常状态，失败得点开才看得见。
        priority: noticeTone === "error" ? 70 : 40,
        placement: "bottom",
      });
    if (recoveredMessage)
      items.push({
        id: `stream-recovered:${recoveredMessage}`,
        message: recoveredMessage,
        tone: "info",
        priority: 30,
        placement: "top",
        dismissAfterMs: 4_000,
      });
    // 「保存中」「已保存」刻意**不产生反馈项**：每次落笔都弹一条"已保存"
    // 只是噪音，而保存成功不需要被宣布——它是保存过程的回音，不是用户必须知道的结论。留在提示条上
    // 的只有失败（上面那条 `save-error`，带「重试保存」出路）。谁把这两条加回来，测试会先变红。
    // 更早的历史只能靠滚动加载，这条交互不能是"你得先知道"的暗门。
    // 每个图表上下文提示一次、自行消失（一次性通知到期后由拥有它的状态清掉，见 onFeedbackDismiss）。
    if (showScrollHint)
      items.push({
        id: "scroll-hint",
        message: translate("需要更早的数据时，按住图表向左拖动（或横向滚轮）。", language),
        tone: "info",
        // 必须排在行情徽章（55）之前：徽章是常驻的，等这条提示消失毫发无损；而提示一旦被挤进
        // "+N 条通知"队列就等于没提示——它存在的全部意义就是被看见。二者不会真冲突：提示只在
        // 有数据时出现，那时徽章最多是信息性的。
        priority: 58,
        placement: "bottom",
        // **刻意不给 `dismissAfterMs`**：反馈层的计时器只为 primary 设（ChartFeedbackLayer 读的是
        // `feedbackPrimary?.dismissAfterMs`），排在队列里的一次性消息就永远轮不到被清——既让
        // "+N 条通知"永久多算一条，又会在它升为 primary 的那一刻凭空复活（正是交接文档里记过的
        // "一次性通知复活"）。生命周期必须由拥有它的状态自己掌握（见 ChartPanel 的独立计时 effect）。
      });
    return selectChartFeedback(items);
  }, [
    activeTool,
    drawingStep,
    indicatorError,
    isLoadingHistory,
    isLoadingLevels,
    language,
    lockedSkipMessage,
    modeBadgeLabel,
    modeBadgeTone,
    noticeMessage,
    noticeTone,
    onCancelDrawing,
    onRetrySave,
    recoveredMessage,
    retryingSave,
    saveError,
    assetSaveStates,
    showScrollHint,
    warmupShortfall,
  ]);
}
