import { act, renderHook, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { describe, expect, it, vi } from "vitest";

import { formatErrorFact } from "@/ui/lib/gateway-client";

import { useSaveQueue } from "./use-save-queue";

function useQueueHarness() {
  const sessionRef = useRef({ generation: 1, symbol: "BTCUSDT" });
  return useSaveQueue(sessionRef);
}

function deferred() {
  let resolve: (() => void) | undefined;
  return {
    promise: new Promise<void>((done) => {
      resolve = done;
    }),
    resolve: () => resolve?.(),
  };
}

describe("useSaveQueue deletion invalidation", () => {
  it("skips an unsent update when a later delete supersedes it", async () => {
    const blocker = deferred();
    const update = vi.fn().mockResolvedValue(undefined);
    const remove = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        () => blocker.promise,
        ["object:blocker"],
        "block",
        "create",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        update,
        ["object-update:line"],
        "update",
        "update",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        remove,
        ["object:line"],
        "delete",
        "delete",
      );
    });
    await act(async () => blocker.resolve());

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(update).not.toHaveBeenCalled();
    expect(result.current.assetSaveStates.line).toBeUndefined();
  });

  it("ignores an in-flight update result after a later delete", async () => {
    const update = deferred();
    const remove = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        () => update.promise,
        ["object-update:line"],
        "update",
        "update",
      );
    });
    await waitFor(() => expect(result.current.assetSaveStates.line).toBe("saving"));
    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        remove,
        ["object:line"],
        "delete",
        "delete",
      );
    });
    await act(async () => update.resolve());

    await waitFor(() => expect(remove).toHaveBeenCalledTimes(1));
    expect(result.current.assetSaveStates.line).toBeUndefined();
  });

  it("allows a create after delete to re-enable later updates", async () => {
    const blocker = deferred();
    const oldUpdate = vi.fn().mockResolvedValue(undefined);
    const remove = vi.fn().mockResolvedValue(undefined);
    const create = vi.fn().mockResolvedValue(undefined);
    const newUpdate = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        () => blocker.promise,
        ["object:blocker"],
        "block",
        "create",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        oldUpdate,
        ["object-update:line"],
        "old",
        "update",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        remove,
        ["object:line"],
        "delete",
        "delete",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        create,
        ["object:line"],
        "create",
        "create",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        newUpdate,
        ["object-update:line"],
        "new",
        "update",
      );
    });
    await act(async () => blocker.resolve());

    await waitFor(() => expect(newUpdate).toHaveBeenCalledTimes(1));
    expect(oldUpdate).not.toHaveBeenCalled();
    expect(remove).toHaveBeenCalledTimes(1);
    expect(create).toHaveBeenCalledTimes(1);
  });
});

describe("useSaveQueue failure accounting", () => {
  it("counts the older failures the single message slot hides", async () => {
    // 队列里压着两处失败，界面上那一格只放得下一句话；「重试」会把两处一起再发，
    // 所以那句话必须说出还有几处，否则第二条就是静默丢失（§2 状态不撒谎）。
    const first = vi.fn().mockRejectedValue(new Error("gateway down"));
    const second = vi.fn().mockRejectedValue(new Error("gateway down"));
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        first,
        ["object-update:line"],
        "a",
        "update",
      );
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        second,
        ["object-update:channel"],
        "b",
        "update",
      );
    });

    await waitFor(() => expect(formatErrorFact(result.current.saveError!)).toContain("还有 1 处未保存"));
    expect(formatErrorFact(result.current.saveError!).startsWith("更新图层未保存")).toBe(true);
  });

  it("names a style-preference failure as a preference, not as a layer", async () => {
    // 偏好写入复用同一条队列与同一个默认 op="update"：失败句写成"更新图层"，
    // 用户就会去画布上找一个从没变过的东西（§2「界面不许承诺它做不到的事」的邻近形态）。
    const failing = vi.fn().mockRejectedValue(new Error("gateway down"));
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        failing,
        ["preference:trendline"],
        "pref-1",
        "update",
      );
    });

    await waitFor(() => expect(formatErrorFact(result.current.saveError!)).toContain("未保存"));
    expect(formatErrorFact(result.current.saveError!).startsWith("工具样式偏好未保存")).toBe(true);
    expect(formatErrorFact(result.current.saveError!)).not.toContain("更新图层");
  });

  it("keeps the failure sentence up while a retry is in flight ", async () => {
    // 此前 `retrySave` 一进来就把那句 error 清掉：点一下那句话消失，失败的话几秒后原样回来，
    // 屏幕上读起来与"没点过"一样——而那是失败态里唯一的出路。
    const blocker = deferred();
    const operation = vi
      .fn()
      .mockRejectedValueOnce(new Error("gateway down"))
      .mockImplementationOnce(() => blocker.promise);
    const { result } = renderHook(useQueueHarness);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        operation,
        ["object-update:line"],
        "line",
        "update",
      );
    });
    await waitFor(() => expect(result.current.saveError).toBeTruthy());

    act(() => {
      result.current.retrySave();
    });
    // 重放还没落地：那句话留着，按钮据此进入"重试中…"。
    expect(result.current.retryingSave).toBe(true);
    expect(result.current.saveError).toBeTruthy();

    await act(async () => blocker.resolve());
    await waitFor(() => expect(result.current.retryingSave).toBe(false));
    expect(result.current.saveError).toBeNull();
  });

  it("reports how many unsaved writes a session switch throws away", async () => {
    const failing = vi.fn().mockRejectedValue(new Error("gateway down"));
    const { result } = renderHook(useQueueHarness);

    // 没有失败待重试时，切换不需要惊动用户。
    let discarded = 0;
    act(() => {
      discarded = result.current.clearQueueContext();
    });
    expect(discarded).toBe(0);

    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        failing,
        ["object-update:line"],
        "a",
        "update",
      );
    });
    await waitFor(() => expect(result.current.saveError).toBeTruthy());

    act(() => {
      discarded = result.current.clearQueueContext();
    });
    expect(discarded).toBe(1);
  });

  it("names a suggestion write as a suggestion, not as a layer update", async () => {
    // 建议操作也走这条队列：那句失败话若照默认档拼成"更新图层未保存"，
    // 会把人支去画布上找一条并没有变过的线。
    const { result } = renderHook(useQueueHarness);
    act(() => {
      void result.current.enqueueSave(
        { generation: 1, symbol: "BTCUSDT" },
        () => Promise.reject(new Error("这条建议已经不在当前列表里")),
        ["suggestion:rpt_1:key_1"],
        "key_1",
        "update",
      );
    });

    await waitFor(() => expect(formatErrorFact(result.current.saveError!)).toContain("建议操作未保存"));
  });
});
