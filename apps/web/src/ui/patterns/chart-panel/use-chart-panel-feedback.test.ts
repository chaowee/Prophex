import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useChartPanelFeedback } from "./use-chart-panel-feedback";

const DEFAULTS = {
  activeTool: null,
  drawingStep: 0,
  indicatorError: null,
  isLoadingHistory: false,
  isLoadingLevels: false,
  lockedSkipMessage: null,
  modeBadgeLabel: "实时流",
  // accent 表示行情正常，此时不产生行情流反馈项。
  modeBadgeTone: "accent",
  noticeMessage: null,
  recoveredMessage: null,
  saveError: null,
  warmupShortfall: 0,
  showScrollHint: false,
} satisfies Parameters<typeof useChartPanelFeedback>[0];

describe("useChartPanelFeedback", () => {
  it("renders nothing when the market mode needs no attention", () => {
    const { result } = renderHook(() => useChartPanelFeedback({ ...DEFAULTS }));
    expect(result.current.items).toHaveLength(0);
    expect(result.current.primary).toBeNull();
  });

  it("lets an in-flight save outrank the stream badge, and go away when it lands ", () => {
    // 此前"进行中"与"结果"共用那 3 秒单槽：保存超过 3 秒界面归于沉默。
    // 现在它跟着真在保存的条数走——行情流徽章（55）被它压住，落地即消失。
    const saving = renderHook(() =>
      useChartPanelFeedback({
        ...DEFAULTS,
        modeBadgeLabel: "实时流",
        modeBadgeTone: "muted",
        assetSaveStates: { a: "saving", b: "saving", c: "saved" },
      }),
    );
    expect(saving.result.current.primary?.id).toBe("save-in-flight");
    expect(saving.result.current.primary?.message).toContain("2 处");

    const landed = renderHook(() =>
      useChartPanelFeedback({ ...DEFAULTS, modeBadgeLabel: "实时流", modeBadgeTone: "muted" }),
    );
    expect(landed.result.current.primary?.id).not.toBe("save-in-flight");
  });

  it("keeps a failing notice above the stream badge ", () => {
    // 优先级 40 原本低于行情流徽章 55、回补中 60：取数失败那句会被"实时流"顶进 +N，
    // 用户看到的是一句正常状态。语气分档之后失败那一半压过一切状态。
    const { result } = renderHook(() =>
      useChartPanelFeedback({
        ...DEFAULTS,
        modeBadgeTone: "muted",
        noticeMessage: "行情更新失败，显示上一份数据。",
        noticeTone: "error",
      }),
    );

    expect(result.current.primary?.id).toBe("notice:行情更新失败，显示上一份数据。");
    expect(result.current.primary?.tone).toBe("error");
    expect(result.current.primary?.priority).toBeGreaterThan(55);
  });

  it("ranks a save error highest and attaches the retry action", () => {
    const onRetrySave = vi.fn();
    const { result } = renderHook(() =>
      useChartPanelFeedback({
        ...DEFAULTS,
        saveError: { kind: "key", zh: "保存失败" },
        isLoadingLevels: true,
        onRetrySave,
      }),
    );

    expect(result.current.primary?.id).toBe("save-error");
    expect(result.current.primary?.tone).toBe("error");
    expect(result.current.primary?.action?.label).toBe("重试保存");
    result.current.primary?.action?.onClick();
    expect(onRetrySave).toHaveBeenCalledTimes(1);
  });

  it("surfaces a degraded market mode with the warning tone but suppresses accent", () => {
    const degraded = renderHook(() =>
      useChartPanelFeedback({ ...DEFAULTS, modeBadgeLabel: "实时流延迟 12s", modeBadgeTone: "warning" }),
    );
    expect(degraded.result.current.primary?.id).toBe("stream:warning:实时流延迟 12s");
    expect(degraded.result.current.primary?.tone).toBe("warning");

    const muted = renderHook(() =>
      useChartPanelFeedback({ ...DEFAULTS, modeBadgeLabel: "行情不可用", modeBadgeTone: "muted" }),
    );
    expect(muted.result.current.primary?.tone).toBe("progress");

    // `getStatusTone` 对"行情源不可用"给的是 error。以前除 warning 外一律折成 progress，
    // 于是这句故障以中性色出现、并走 polite 播报（`ChartFeedbackLayer` 只对 error 用 assertive）。
    const down = renderHook(() =>
      useChartPanelFeedback({ ...DEFAULTS, modeBadgeLabel: "行情不可用", modeBadgeTone: "error" }),
    );
    expect(down.result.current.primary?.id).toBe("stream:error:行情不可用");
    expect(down.result.current.primary?.tone).toBe("error");
  });

  it("keeps independent loading and notice items together", () => {
    const { result } = renderHook(() =>
      useChartPanelFeedback({
        ...DEFAULTS,
        isLoadingHistory: true,
        isLoadingLevels: true,
        noticeMessage: "已保存视图",
      }),
    );

    expect(result.current.items.map((item) => item.id).sort()).toEqual([
      "history-loading",
      "levels-loading",
      "notice:已保存视图",
    ]);
  });

  it("never announces save progress or success — the failure notice is the only save feedback left", () => {
    // 用户明确要求删掉「已保存」「保存中...」：每次落笔都弹一条"已保存"只是噪音。这条断言钉的是
    // **缺失**——正因为它什么都不产生，没有断言的话，下一次顺手把提示加回来不会有任何信号。
    // （保存状态已从本 hook 的入参里摘掉，所以这里能出现的保存类条目只剩失败那条。）
    const { result } = renderHook(() => useChartPanelFeedback({ ...DEFAULTS }));
    expect(result.current.items.filter((item) => item.id.startsWith("save"))).toEqual([]);
    expect(result.current.primary).toBeNull();

    // 但失败必须说话：静默的失败比噪音更糟。（它带「重试保存」这条出路，见上面的用例。）
    const failed = renderHook(() =>
      useChartPanelFeedback({
        ...DEFAULTS,
        saveError: { kind: "key", zh: "更新图层未保存：网络不可用" },
      }),
    );
    expect(failed.result.current.primary).toMatchObject({
      id: "save-error",
      message: { kind: "key", zh: "更新图层未保存：网络不可用" },
      tone: "error",
      placement: "bottom",
    });
  });

  it("hints that dragging left loads earlier data, and leaves its lifetime to the owner", () => {
    const hinted = renderHook(() => useChartPanelFeedback({ ...DEFAULTS, showScrollHint: true }));
    const item = hinted.result.current.items.find((entry) => entry.id === "scroll-hint");
    expect(item?.message).toContain("按住图表向左拖动");
    // **刻意没有 `dismissAfterMs`**：层的计时器只为 primary 设，排在队列里的一次性消息会永远轮不到
    // 被清——既让"+N 条通知"永久多算一条，又会在它升为 primary 时复活。生命周期归拥有者（ChartPanel）。
    // 谁把它改回去，这条断言会先变红，逼人重新想清楚两套计时并存的问题。
    expect(item?.dismissAfterMs).toBeUndefined();

    // 不能无条件提示：没有加载更早历史的入口时，那句话就是在承诺做不到的事。
    const silent = renderHook(() => useChartPanelFeedback({ ...DEFAULTS, showScrollHint: false }));
    expect(silent.result.current.items.find((entry) => entry.id === "scroll-hint")).toBeUndefined();
  });

  it("explains an insufficient history instead of leaving a bare n/a", () => {
    const { result } = renderHook(() => useChartPanelFeedback({ ...DEFAULTS, warmupShortfall: 507 }));

    const item = result.current.items.find((entry) => entry.id === "warmup-shortfall");
    expect(item?.tone).toBe("warning");
    expect(item?.message).toContain("还差 507 根");
  });

  it("names the active drawing tool and its step, and offers a visible cancel", () => {
    const onCancelDrawing = vi.fn();
    const { result } = renderHook(() =>
      useChartPanelFeedback({ ...DEFAULTS, activeTool: "horizontal_line", drawingStep: 1, onCancelDrawing }),
    );

    expect(result.current.primary?.id).toBe("drawing:horizontal_line:1");
    expect(result.current.primary?.message).toContain("水平线");
    expect(result.current.primary?.message).toContain("第 1 步");
    // Esc 是快捷键，不能是唯一出口：这条提示上必须有一个可点的取消。
    expect(result.current.primary?.action?.label).toBe("取消绘制");
    result.current.primary?.action?.onClick();
    expect(onCancelDrawing).toHaveBeenCalledTimes(1);
  });

  it("reads the per-step instruction for tools that have one", () => {
    // 逐步指引：第 4 步的谐波念的是"点击 C"，不是那句静态总纲。
    const { result } = renderHook(() => useChartPanelFeedback({ ...DEFAULTS, activeTool: "harmonic", drawingStep: 4 }));
    expect(result.current.primary?.message).toContain("点击 C");

    // 越界（不该发生，但结构上可能）回落静态句，而不是念 undefined。
    const fallback = renderHook(() => useChartPanelFeedback({ ...DEFAULTS, activeTool: "harmonic", drawingStep: 99 }));
    expect(fallback.result.current.primary?.message).toContain("依次点击 X、A、B、C、D 五个点");
  });
});
