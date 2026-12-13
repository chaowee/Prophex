import { describe, expect, it, vi } from "vitest";

import { applyLiveBaseline, applySseLine, draftHasContent, emptyDraft } from "./chat-stream";
import { createSseDeltaBatcher } from "./chat-stream-controllers";

describe("chat stream draft", () => {
  it("keeps step notices, compaction and tool metadata in the draft", () => {
    let draft = emptyDraft();
    draft = applySseLine(draft, { seq: null, event: { type: "step_notice", step: 8 } }, vi.fn());
    draft = applySseLine(
      draft,
      { seq: 1, event: { type: "compaction", summary_seq: 10, shadowed_count: 12 } },
      vi.fn(),
    );
    draft = applySseLine(
      draft,
      {
        seq: null,
        event: {
          type: "tool_start",
          call_id: "c1",
          name: "get_kline_range",
          args_summary: '{"symbol":"BTCUSDT"}',
        },
      },
      vi.fn(),
    );
    draft = applySseLine(
      draft,
      {
        seq: 2,
        event: {
          type: "tool_result",
          call_id: "c1",
          name: "get_kline_range",
          status: "ok",
          as_of: "2026-11-07",
          source: "market_store",
          truncated: true,
        },
      },
      vi.fn(),
    );

    expect(draft.stepNotice).toBe(8);
    expect(draft.compactionCount).toBe(12);
    expect(draft.toolTrace[0]).toMatchObject({
      status: "ok",
      as_of: "2026-11-07",
      source: "market_store",
      truncated: true,
    });
    expect(draftHasContent(draft)).toBe(true);
  });

  it("routes error events to the drawer and leaves the draft intact", () => {
    const onError = vi.fn();
    const draft = applySseLine(
      emptyDraft(),
      { seq: null, event: { type: "error", code: "x", message: "失败原因", recoverable: false } },
      onError,
    );
    // 错误以事实出：渲染层按当前语言组装（zh 面 = 网关原话，EN 面分档兜底）。
    expect(onError).toHaveBeenCalledWith({
      kind: "gateway",
      error: new Error("失败原因"),
      subject: "会话",
    });
    expect(draft).toEqual(emptyDraft());
  });

  it("applies deltas only when their revision advances", () => {
    let draft = emptyDraft();
    draft = applySseLine(draft, { seq: null, event: { type: "text_delta", text: "A", revision: 1 } }, vi.fn());
    draft = applySseLine(draft, { seq: null, event: { type: "text_delta", text: "B", revision: 2 } }, vi.fn());
    expect(draft).toMatchObject({ text: "AB", textRevision: 2 });

    const stale = applySseLine(draft, { seq: null, event: { type: "text_delta", text: "X", revision: 2 } }, vi.fn());
    expect(stale).toBe(draft);

    draft = applySseLine(draft, { seq: null, event: { type: "text_delta", text: "C", revision: 3 } }, vi.fn());
    expect(draft).toMatchObject({ text: "ABC", textRevision: 3 });
  });

  it("replaces the draft with a newer baseline and keeps a newer draft", () => {
    const baseline = {
      turn_id: "t1",
      text: "基线正文",
      thinking: "基线思考",
      text_revision: 7,
      thinking_revision: 2,
    };
    const stale = {
      ...emptyDraft(),
      turnId: "t1",
      text: "旧草稿",
      textRevision: 6,
      thinking: "旧思考",
      thinkingRevision: 1,
    };
    expect(applyLiveBaseline(stale, baseline)).toMatchObject({
      text: "基线正文",
      textRevision: 7,
      thinking: "基线思考",
      thinkingRevision: 2,
    });

    const newer = { ...stale, text: "更新", textRevision: 8 };
    expect(applyLiveBaseline(newer, baseline).text).toBe("更新");

    const otherTurn = applyLiveBaseline(newer, {
      ...baseline,
      turn_id: "t2",
      text: "新一轮",
      text_revision: 1,
      thinking: "新一轮思考",
      thinking_revision: 1,
    });
    expect(otherTurn).toMatchObject({
      turnId: "t2",
      text: "新一轮",
      textRevision: 1,
      thinking: "新一轮思考",
      thinkingRevision: 1,
      toolTrace: [],
    });
  });

  it("routes recoverable errors to the notice instead of the failure drawer", () => {
    const onError = vi.fn();
    const onNotice = vi.fn();
    const draft = applySseLine(
      emptyDraft(),
      {
        seq: null,
        event: {
          type: "error",
          code: "stream_overflow",
          message: "连接积压，正在从日志续传。",
          recoverable: true,
        },
      },
      onError,
      onNotice,
    );
    expect(onNotice).toHaveBeenCalledWith("连接积压，正在从日志续传。");
    expect(onError).not.toHaveBeenCalled();
    expect(draft).toEqual(emptyDraft());
  });

  it("routes transient notices to the notice slot", () => {
    const onError = vi.fn();
    const onNotice = vi.fn();
    const draft = applySseLine(
      emptyDraft(),
      { seq: null, event: { type: "notice", kind: "retry", message: "正在重试" } },
      onError,
      onNotice,
    );
    expect(onNotice).toHaveBeenCalledWith("正在重试");
    expect(onError).not.toHaveBeenCalled();
    expect(draft).toEqual(emptyDraft());
  });

  it("applies live_snapshot events and separates multi-step prose across tool calls", () => {
    let draft = emptyDraft();
    draft = applySseLine(
      draft,
      {
        seq: null,
        event: {
          type: "live_snapshot",
          turn_id: "t_snap",
          text: "第一步说明",
          thinking: "第一步思考",
          text_revision: 2,
          thinking_revision: 1,
        },
      },
      vi.fn(),
    );
    expect(draft).toMatchObject({
      turnId: "t_snap",
      text: "第一步说明",
      thinking: "第一步思考",
      textRevision: 2,
      thinkingRevision: 1,
    });

    draft = applySseLine(
      draft,
      {
        seq: 5,
        event: { type: "tool_start", call_id: "c1", name: "get_market_snapshot", args_summary: "{}" },
      },
      vi.fn(),
    );
    draft = applySseLine(
      draft,
      { seq: null, event: { type: "thinking_delta", text: "第二步思考", revision: 2 } },
      vi.fn(),
    );
    draft = applySseLine(draft, { seq: null, event: { type: "text_delta", text: "第二步回答", revision: 3 } }, vi.fn());
    expect(draft.thinking).toBe("第一步思考\n\n第二步思考");
    expect(draft.text).toBe("第一步说明\n\n第二步回答");
  });

  it("cancels pending rAF deltas without resurrecting a cleared draft and routes errors outside setStreaming", () => {
    const rafQueue: Array<() => void> = [];
    vi.stubGlobal("window", {
      requestAnimationFrame: (cb: FrameRequestCallback) => {
        rafQueue.push(() => cb(0));
        return rafQueue.length;
      },
      cancelAnimationFrame: () => undefined,
    });
    try {
      let state: ReturnType<typeof emptyDraft> | null = emptyDraft();
      let insideUpdater = false;
      const sideEffectsInUpdater: string[] = [];
      const setStreaming = vi.fn((updater: unknown) => {
        if (typeof updater === "function") {
          insideUpdater = true;
          state = (updater as (prev: ReturnType<typeof emptyDraft> | null) => ReturnType<typeof emptyDraft> | null)(
            state,
          );
          insideUpdater = false;
        } else {
          state = updater as ReturnType<typeof emptyDraft> | null;
        }
      });
      const setStreamError = vi.fn(() => {
        if (insideUpdater) sideEffectsInUpdater.push("error");
      });
      const setStreamNotice = vi.fn(() => {
        if (insideUpdater) sideEffectsInUpdater.push("notice");
      });

      const batcher = createSseDeltaBatcher(setStreaming, setStreamError, setStreamNotice);
      // 首包直通上屏，同帧后续增量进入 rAF 队列
      batcher.enqueue({ seq: null, event: { type: "text_delta", text: "A", revision: 1 } });
      batcher.enqueue({ seq: null, event: { type: "text_delta", text: "B", revision: 2 } });
      expect(state?.text).toBe("A");

      // 非增量 notice/error 立即冲刷且不得在 setStreaming updater 内触发副作用
      batcher.enqueue({ seq: null, event: { type: "notice", kind: "retry", message: "重试中" } });
      expect(state?.text).toBe("AB");
      expect(setStreamNotice).toHaveBeenCalledWith("重试中");
      expect(sideEffectsInUpdater).toEqual([]);

      // 流报错收口时清空草稿并 cancel：后续残留帧或事件绝不得复活草稿
      batcher.enqueue({ seq: null, event: { type: "text_delta", text: "C", revision: 3 } });
      batcher.enqueue({ seq: null, event: { type: "text_delta", text: "D", revision: 4 } });
      batcher.cancel();
      state = null;
      while (rafQueue.length > 0) rafQueue.shift()?.();
      expect(state).toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
