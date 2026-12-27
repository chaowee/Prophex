/**
 * Chat 流式草稿的纯函数与形状。
 *
 * 与 `use-chat-session` 分开：状态机在 hook 里，这里只做无副作用的增量合并与游标，
 * 单测可以直接驱动，不必挂 React。
 */

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatUiGenerating } from "@/generated/gateway-response-contracts";

export interface ChatStreamingDraft {
  turnId: string | null;
  thinking: string;
  text: string;
  /** 已收到的 thinking/text 累计 chunk 序号；重连基线用同一口径去重。 */
  thinkingRevision: number;
  textRevision: number;
  /** 工具步骤开启后，下一步首段非空思考/正文与前步之间补空行分隔。 */
  needsThinkingStepBreak?: boolean;
  needsTextStepBreak?: boolean;
  /** 本轮已见的工具轨迹（tool_start/tool_result 成对推进）。 */
  toolTrace: Array<{
    call_id: string;
    name: string;
    args_summary: string;
    status: "ok" | "error" | null;
    as_of: string | null;
    source: string | null;
    truncated: boolean;
  }>;
  /** 本轮收到过的压缩事件：实时显示“早期对话已压缩”，不等 turn_end 重取投影。 */
  compactionCount: number;
  /** 第 8 步软提示：仍在查，不阻断。 */
  stepNotice: number | null;
}

export type ChatStreamStatus = "idle" | "connecting" | "streaming" | "reconnecting" | "stalled";

/** 流式草稿有没有内容：空草稿时不与投影里的「生成中」占位同时出现。 */
export function draftHasContent(draft: ChatStreamingDraft | null): boolean {
  return (
    draft !== null &&
    (draft.text.length > 0 ||
      draft.thinking.length > 0 ||
      draft.toolTrace.length > 0 ||
      draft.compactionCount > 0 ||
      draft.stepNotice !== null)
  );
}

export function emptyDraft(): ChatStreamingDraft {
  return {
    turnId: null,
    thinking: "",
    text: "",
    thinkingRevision: 0,
    textRevision: 0,
    toolTrace: [],
    compactionCount: 0,
    stepNotice: null,
  };
}

interface TurnStartGate {
  started: Promise<void>;
  markStarted: () => void;
  failStarted: (error: unknown) => void;
}

/** 首个 `turn_start`（或失败）之前保持 pending：调用方等它再返回，乐观状态不会先收。 */
export function createTurnStartGate(): TurnStartGate {
  let settled = false;
  let resolveStarted!: () => void;
  let rejectStarted!: (error: unknown) => void;
  const started = new Promise<void>((resolve, reject) => {
    resolveStarted = resolve;
    rejectStarted = reject;
  });
  return {
    started,
    markStarted: () => {
      if (settled) return;
      settled = true;
      resolveStarted();
    },
    failStarted: (error: unknown) => {
      if (settled) return;
      settled = true;
      rejectStarted(error);
    },
  };
}

/**
 * 把投影里的 live 基线合进草稿。
 *
 * 基线只含网关已 flush 的正文；比现有 revision 旧就保留草稿（投影可能比 live 慢）；
 * 换了 turn 就整张重置，避免把上一轮的正文带进新一轮。
 */
export function applyLiveBaseline(
  draft: ChatStreamingDraft,
  generating: Pick<ChatUiGenerating, "turn_id" | "text" | "thinking" | "text_revision" | "thinking_revision">,
): ChatStreamingDraft {
  const turnChanged = draft.turnId !== null && draft.turnId !== generating.turn_id;
  const base = turnChanged ? emptyDraft() : draft;
  const textNewer = generating.text_revision >= base.textRevision;
  const thinkingNewer = generating.thinking_revision >= base.thinkingRevision;
  if (!turnChanged && !textNewer && !thinkingNewer) return draft;
  return {
    ...base,
    turnId: generating.turn_id,
    text: textNewer ? generating.text : base.text,
    thinking: thinkingNewer ? generating.thinking : base.thinking,
    textRevision: Math.max(base.textRevision, generating.text_revision),
    thinkingRevision: Math.max(base.thinkingRevision, generating.thinking_revision),
  };
}

function appendAcrossStep(existing: string, incoming: string, needsBreak: boolean | undefined): string {
  if (!incoming) return existing;
  if (needsBreak && existing.length > 0 && !existing.endsWith("\n") && !incoming.startsWith("\n")) {
    return `${existing}\n\n${incoming}`;
  }
  return existing + incoming;
}

export function applySseLine(
  draft: ChatStreamingDraft,
  line: ChatSseLine,
  onError: (fact: ErrorFact) => void,
  onNotice?: (message: string) => void,
): ChatStreamingDraft {
  const event = line.event;
  switch (event.type) {
    case "turn_start":
      return { ...draft, turnId: event.turn_id };
    case "live_snapshot":
      return applyLiveBaseline(draft, event);
    case "thinking_delta": {
      const revision = event.revision ?? draft.thinkingRevision + 1;
      if (revision <= draft.thinkingRevision) return draft;
      return {
        ...draft,
        thinking: appendAcrossStep(draft.thinking, event.text, draft.needsThinkingStepBreak),
        thinkingRevision: revision,
        needsThinkingStepBreak: event.text.length > 0 ? false : draft.needsThinkingStepBreak,
      };
    }
    case "text_delta": {
      const revision = event.revision ?? draft.textRevision + 1;
      if (revision <= draft.textRevision) return draft;
      return {
        ...draft,
        text: appendAcrossStep(draft.text, event.text, draft.needsTextStepBreak),
        textRevision: revision,
        needsTextStepBreak: event.text.length > 0 ? false : draft.needsTextStepBreak,
      };
    }
    case "tool_start": {
      // 重连重放会把本 turn 已投递的 tool_start 再发一遍：按 call_id 去重，
      // 否则轨迹行重复、"共 N 项"翻倍，直到 turn_end 收口才自愈。
      if (draft.toolTrace.some((entry) => entry.call_id === event.call_id)) return draft;
      return {
        ...draft,
        needsThinkingStepBreak: draft.thinking.length > 0 ? true : draft.needsThinkingStepBreak,
        needsTextStepBreak: draft.text.length > 0 ? true : draft.needsTextStepBreak,
        toolTrace: [
          ...draft.toolTrace,
          {
            call_id: event.call_id,
            name: event.name,
            args_summary: event.args_summary,
            status: null,
            as_of: null,
            source: null,
            truncated: false,
          },
        ],
      };
    }
    case "tool_result":
      return {
        ...draft,
        toolTrace: draft.toolTrace.map((entry) =>
          entry.call_id === event.call_id
            ? {
                ...entry,
                status: event.status,
                as_of: event.as_of,
                source: event.source,
                truncated: event.truncated,
              }
            : entry,
        ),
      };
    case "step_notice":
      return { ...draft, stepNotice: event.step };
    case "compaction":
      return { ...draft, compactionCount: event.shadowed_count };
    case "turn_end":
    default:
      return draft;
    case "notice":
      onNotice?.(event.message);
      return draft;
    case "error":
      // 可恢复的传输错误（如 stream_overflow）走提示位，不占终态错误条；
      // 调用方没给 onNotice 时退回错误位。
      if (event.recoverable && onNotice !== undefined) {
        onNotice(event.message || event.code);
        return draft;
      }
      // turn 失败的原因（如 api_key_missing、上下文超限）如实上屏——
      // 用户刚发的那条消息没有任何回答时，这句话就是回答的位置上该有的解释。
      // 网关消息按请求语言出：存成事实，渲染层按当前界面语言做分档兜底。
      // 只有错误码时**原样透出码本身**：缺文案必须可见，不能被一句"会话当前不可用"盖住。
      onError(event.message ? gatewayErrorFact(new Error(event.message), "会话") : { kind: "key", zh: event.code });
      return draft;
  }
}
