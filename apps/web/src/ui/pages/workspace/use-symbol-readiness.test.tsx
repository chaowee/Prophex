import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import type { SymbolReadinessSeed } from "./symbol-readiness";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import { useSelectedSymbolSeed, useSymbolReadiness } from "./use-symbol-readiness";

function watchlistItem(overrides: Partial<MarketSymbolsResponseItem> = {}): MarketSymbolsResponseItem {
  return {
    symbol: "BTCUSDT",
    price: "77800.00",
    change_24h: "+0.80%",
    analysis_status: "idle",
    direction: null,
    last_conclusion_at: null,
    data_source: "live",
    market_available: true,
    status_message: null,
    status_code: null,
    ...overrides,
  };
}

function seed(overrides: Partial<SymbolReadinessSeed> = {}): SymbolReadinessSeed {
  return { symbol: "BTCUSDT", analysisStatus: "idle", dataSource: "live", marketAvailable: true, ...overrides };
}

const runningTask = {
  symbol: "BTCUSDT",
  status: "running",
  finished_at: null,
  stage_progress: { current_label: null },
} as unknown as TaskResponse;

type ReadinessInput = Parameters<typeof useSymbolReadiness>[0];

function readinessInput(overrides: Partial<ReadinessInput> = {}): ReadinessInput {
  return {
    symbol: "BTCUSDT",
    seed: seed(),
    task: null,
    taskConfirmed: true,
    taskProbeNotice: null,
    detailSymbol: null,
    detailDataSource: null,
    marketSourceDown: false,
    ...overrides,
  };
}

describe("useSelectedSymbolSeed", () => {
  it("keeps the seed identity across quote ticks but updates when readiness fields change", () => {
    const item = watchlistItem();
    const { result, rerender } = renderHook(
      ({ symbols }: { symbols: MarketSymbolsResponseItem[] | null }) => useSelectedSymbolSeed(symbols, "BTCUSDT"),
      { initialProps: { symbols: [item] } },
    );
    const first = result.current;

    expect(first).toEqual({
      symbol: "BTCUSDT",
      analysisStatus: "idle",
      dataSource: "live",
      marketAvailable: true,
    });

    // 报价 tick 会换 item 身份，但 readiness 字段没变：seed 必须保持同一对象。
    rerender({ symbols: [{ ...item, price: "77900.00" }] });
    expect(result.current).toBe(first);
    expect(first).not.toBeNull();
    expect(result.current).toBe(first);

    rerender({ symbols: [{ ...item, analysis_status: "running" }] });
    expect(result.current).not.toBe(first);
    expect(result.current?.analysisStatus).toBe("running");
  });
});

describe("useSymbolReadiness", () => {
  it("keeps a running task across a symbol round-trip until a fresh probe clears it", () => {
    const { result, rerender } = renderHook((props: ReadinessInput) => useSymbolReadiness(props), {
      initialProps: readinessInput({ task: runningTask }),
    });
    expect(result.current.task.kind).toBe("active");

    // 切到另一个币：任务态回到 seed 的 idle，但 BTC 的 running 缓存不能被丢掉。
    rerender(readinessInput({ symbol: "ETHUSDT", seed: seed({ symbol: "ETHUSDT" }), taskConfirmed: false }));
    expect(result.current.task.kind).toBe("idle");

    // 切回 BTC：probe 还没回来、seed 仍是旧 idle，缓存必须把按钮继续按住。
    rerender(readinessInput({ taskConfirmed: false }));
    expect(result.current.task.kind).toBe("active");
    expect(result.current.canStart).toBe(false);

    // probe 答上来：缓存清除，回到 idle。
    rerender(readinessInput({ taskConfirmed: true }));
    expect(result.current.task.kind).toBe("idle");
    expect(result.current.canStart).toBe(true);

    // 再切走再切回：缓存已经在 probe 成功时清掉，不会复活旧任务。
    rerender(readinessInput({ symbol: "ETHUSDT", seed: seed({ symbol: "ETHUSDT" }), taskConfirmed: false }));
    rerender(readinessInput({ taskConfirmed: false }));
    expect(result.current.task.kind).toBe("idle");
  });

  it("clears the running cache when the observed task reaches a terminal state", () => {
    const completed = {
      ...runningTask,
      status: "completed",
      finished_at: "2026-11-01T00:05:00Z",
    } as TaskResponse;
    const { result, rerender } = renderHook((props: ReadinessInput) => useSymbolReadiness(props), {
      initialProps: readinessInput({ task: runningTask }),
    });
    expect(result.current.task.kind).toBe("active");

    act(() => {
      rerender(readinessInput({ task: completed }));
    });
    expect(result.current.task.kind).toBe("terminal");

    rerender(readinessInput({ symbol: "ETHUSDT", seed: seed({ symbol: "ETHUSDT" }), taskConfirmed: false }));
    rerender(readinessInput({ taskConfirmed: false }));
    expect(result.current.task.kind).toBe("idle");
  });
});
