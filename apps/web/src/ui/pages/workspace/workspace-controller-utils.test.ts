import { describe, expect, it } from "vitest";

import type { ChartIndicatorInstance } from "@/ui/domains/workspace/chart-panel";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";

import {
  CHART_DISPLAY_LIMIT,
  CHART_WINDOW_MARGIN,
  chartWindowBars,
  computeWarmupBars,
  historyAnchor,
  isActiveTask,
  liveFramePrice,
  mergeChartResponses,
  mergeRealtimeChartPoint,
  normalizePointTs,
  realtimeMergeVerdict,
  resolveMarketAvailability,
  shouldLoadReportDetail,
  toWorkspaceTaskStatus,
  trimChartPoints,
} from "./workspace-controller-utils";

const baseChart = {
  symbol: "BTCUSDT",
  timeframe: "1h",
  points: [
    {
      ts: "2026-07-23T09:00:00Z",
      open: "100",
      high: "102",
      low: "99",
      close: "101",
      volume: "10",
      quote_volume: null,
      trade_count: null,
      taker_buy_base_volume: null,
      taker_buy_quote_volume: null,
    },
    {
      ts: "2026-07-23T10:00:00Z",
      open: "101",
      high: "103",
      low: "100",
      close: "102",
      volume: "12",
      quote_volume: null,
      trade_count: null,
      taker_buy_base_volume: null,
      taker_buy_quote_volume: null,
    },
  ],
  data_source: "live" as const,
  market_available: true,
  status_message: null,
  status_code: null,
  snapshot_at: null,
  refreshed_at: null,
  // 完整性声明是必填的：这些用例关心的是合并/裁切，按"完整"给。
  coverage: { complete: true, missing: [] },
};

describe("mergeRealtimeChartPoint", () => {
  it("replaces the active candle without rebuilding or sorting earlier points", () => {
    const next = mergeRealtimeChartPoint(baseChart, {
      symbol: "BTCUSDT",
      timeframe: "1h",
      point: { ...baseChart.points[1]!, close: "102.5" },
      snapshotAt: "2026-07-23T10:01:00Z",
    });

    expect(next?.points).toHaveLength(2);
    expect(next?.points[0]).toBe(baseChart.points[0]);
    expect(next?.points[1]?.close).toBe("102.5");
  });

  it("appends a newly closed candle and ignores another symbol", () => {
    const appended = mergeRealtimeChartPoint(baseChart, {
      symbol: "BTCUSDT",
      timeframe: "1h",
      point: {
        ts: "2026-07-23T11:00:00Z",
        open: "102",
        high: "104",
        low: "101",
        close: "103",
        volume: "13",
        quote_volume: null,
        trade_count: null,
        taker_buy_base_volume: null,
        taker_buy_quote_volume: null,
      },
      snapshotAt: "2026-07-23T11:00:00Z",
    });
    const ignored = mergeRealtimeChartPoint(baseChart, {
      symbol: "ETHUSDT",
      timeframe: "1h",
      point: baseChart.points[1]!,
      snapshotAt: "2026-07-23T10:01:00Z",
    });

    expect(appended?.points).toHaveLength(3);
    expect(ignored).toBe(baseChart);
  });
});

describe("normalizePointTs", () => {
  const point = (ts: string, close: string) => ({
    ts,
    open: "100",
    high: "102",
    low: "99",
    close,
    volume: "10",
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  });

  it("rewrites the stream format into the REST serialization, and is idempotent", () => {
    expect(normalizePointTs("2026-07-23T10:00:00+00:00")).toBe("2026-07-23T10:00:00Z");
    expect(normalizePointTs("2026-07-23T10:00:00Z")).toBe("2026-07-23T10:00:00Z");
  });

  it("leaves an unparseable ts untouched instead of inventing one", () => {
    expect(normalizePointTs("not-a-time")).toBe("not-a-time");
  });

  it("lets a normalized frame replace the REST-keyed forming candle instead of duplicating it", () => {
    // 回归：REST 窗口是 `…Z`，实时帧是 `…+00:00`——不归一的话，同一根 K 会被当成两根，
    // 帧被插到旧键前面，窗口右端冻在旧键上而每次合并都"成功"（图冻、读数还说实时）。
    const frameTs = normalizePointTs("2026-07-23T10:00:00+00:00");
    const next = mergeRealtimeChartPoint(baseChart, {
      symbol: "BTCUSDT",
      timeframe: "1h",
      point: point(frameTs, "105.5"),
      snapshotAt: "2026-07-23T10:00:01Z",
    });
    expect(next?.points).toHaveLength(2);
    expect(next?.points.at(-1)?.ts).toBe("2026-07-23T10:00:00Z");
    expect(next?.points.at(-1)?.close).toBe("105.5");
  });
});

describe("mergeChartResponses", () => {
  it("merges overlapping windows in ts order with incoming overriding on equal ts", () => {
    const older = {
      ...baseChart,
      points: [
        {
          ts: "2026-07-23T07:00:00Z",
          open: "98",
          high: "99",
          low: "97",
          close: "98",
          volume: "8",
          quote_volume: null,
          trade_count: null,
          taker_buy_base_volume: null,
          taker_buy_quote_volume: null,
        },
        {
          ts: "2026-07-23T08:00:00Z",
          open: "98",
          high: "100",
          low: "97",
          close: "99",
          volume: "9",
          quote_volume: null,
          trade_count: null,
          taker_buy_base_volume: null,
          taker_buy_quote_volume: null,
        },
      ],
    };
    const revised = {
      ...baseChart,
      points: [
        {
          ts: "2026-07-23T09:00:00Z",
          open: "100",
          high: "102",
          low: "99",
          close: "101",
          volume: "10",
          quote_volume: null,
          trade_count: null,
          taker_buy_base_volume: null,
          taker_buy_quote_volume: null,
        },
        // 同 ts 修订：incoming 覆盖
        {
          ts: "2026-07-23T10:00:00Z",
          open: "101",
          high: "103",
          low: "100",
          close: "102.9",
          volume: "12",
          quote_volume: null,
          trade_count: null,
          taker_buy_base_volume: null,
          taker_buy_quote_volume: null,
        },
      ],
    };
    const merged = mergeChartResponses(older, revised);

    expect(merged.points.map((point) => point.ts)).toEqual([
      "2026-07-23T07:00:00Z",
      "2026-07-23T08:00:00Z",
      "2026-07-23T09:00:00Z",
      "2026-07-23T10:00:00Z",
    ]);
    expect(merged.points[3]?.close).toBe("102.9");
    expect(merged.symbol).toBe("BTCUSDT");
  });

  it("returns incoming when symbol or timeframe differs", () => {
    const otherSymbol = { ...baseChart, symbol: "ETHUSDT" };
    expect(mergeChartResponses(baseChart, otherSymbol)).toBe(otherSymbol);
  });

  it("can keep the newer metadata when the incoming batch is older history", () => {
    const current = { ...baseChart, snapshot_at: "2026-07-23T10:05:00Z" };
    const olderBatch = {
      ...baseChart,
      points: [
        {
          ts: "2026-07-23T07:00:00Z",
          open: "98",
          high: "99",
          low: "97",
          close: "98",
          volume: "8",
          quote_volume: null,
          trade_count: null,
          taker_buy_base_volume: null,
          taker_buy_quote_volume: null,
        },
      ],
      snapshot_at: "2026-07-23T07:00:00Z",
    };

    // 默认（刷新与实时推进靠它）：元数据取 incoming。
    expect(mergeChartResponses(current, olderBatch).snapshot_at).toBe("2026-07-23T07:00:00Z");

    // 历史前插：必须显式保留较新那批，否则工具条「更新时间」随每次左滚往回跳。
    const prepended = mergeChartResponses(current, olderBatch, { metadataFrom: "current" });
    expect(prepended.snapshot_at).toBe("2026-07-23T10:05:00Z");
    expect(prepended.points.map((point) => point.ts)).toEqual([
      "2026-07-23T07:00:00Z",
      "2026-07-23T09:00:00Z",
      "2026-07-23T10:00:00Z",
    ]);
  });
});

const bars = (count: number) =>
  Array.from({ length: count }, (_, index) => ({
    ts: new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString(),
    open: "1",
    high: "1",
    low: "1",
    close: "1",
    volume: "1",
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }));

describe("chartWindowBars", () => {
  it("adds the warm-up band and a screen of margin to the display window", () => {
    expect(chartWindowBars(0)).toBe(CHART_DISPLAY_LIMIT + CHART_WINDOW_MARGIN);
    expect(chartWindowBars(507)).toBe(CHART_DISPLAY_LIMIT + 507 + CHART_WINDOW_MARGIN);
  });

  it("never shrinks the budget for a negative input", () => {
    expect(chartWindowBars(-5)).toBe(CHART_DISPLAY_LIMIT + CHART_WINDOW_MARGIN);
  });
});

describe("trimChartPoints", () => {
  it("keeps the newest points by default, so the live edge stays in the window", () => {
    const points = bars(chartWindowBars(0) + 40);
    const trimmed = trimChartPoints({ ...baseChart, points }, chartWindowBars(0));

    expect(trimmed.points).toHaveLength(chartWindowBars(0));
    expect(trimmed.points[0]?.ts).toBe(points[40]?.ts);
    expect(trimmed.points.at(-1)?.ts).toBe(points.at(-1)?.ts);
  });

  it("keeps the oldest points when the caller is browsing history", () => {
    // 左滚时窗口要往左滑：该丢的是屏幕外那几根最新的，留下的仍是最旧的一批。
    const points = bars(chartWindowBars(0) + 40);
    const trimmed = trimChartPoints({ ...baseChart, points }, chartWindowBars(0), "oldest");

    expect(trimmed.points).toHaveLength(chartWindowBars(0));
    expect(trimmed.points[0]?.ts).toBe(points[0]?.ts);
    expect(trimmed.points.at(-1)?.ts).toBe(points[chartWindowBars(0) - 1]?.ts);
  });

  it("keeps the response untouched below the budget in either direction", () => {
    expect(trimChartPoints(baseChart, chartWindowBars(0))).toBe(baseChart);
    expect(trimChartPoints(baseChart, chartWindowBars(0), "oldest")).toBe(baseChart);
  });

  it("keeps warm-up bars that the plain display budget would have trimmed", () => {
    // 预热根排在整个序列最前面：只按显示预算裁，最先丢的就是它们，指标会退回 n/a。
    const points = bars(chartWindowBars(0) + 40);
    const response = { ...baseChart, points };

    expect(trimChartPoints(response, CHART_DISPLAY_LIMIT).points).toHaveLength(CHART_DISPLAY_LIMIT);
    expect(trimChartPoints(response, chartWindowBars(40), "oldest").points).toHaveLength(points.length);
  });
});

describe("computeWarmupBars", () => {
  const instance = (type: ChartIndicatorInstance["type"], params: number[]): ChartIndicatorInstance => ({
    id: `${type}-1`,
    type,
    params,
  });

  it("takes three times the largest param, so an EMA169 gets 507 warm-up bars", () => {
    expect(computeWarmupBars([instance("ema", [12, 144, 169])])).toBe(507);
    expect(computeWarmupBars([instance("volume", [5, 10, 20])])).toBe(60);
  });

  it("takes the maximum across several enabled instances", () => {
    expect(computeWarmupBars([instance("ma", [5, 60]), instance("boll", [20, 2])])).toBe(180);
  });

  it("is zero when nothing needs history, so the first load stays at the display window", () => {
    expect(computeWarmupBars([])).toBe(0);
    expect(computeWarmupBars([instance("pvt", [])])).toBe(0);
  });

  it("ignores non-finite params instead of producing NaN", () => {
    expect(computeWarmupBars([instance("ma", [Number.NaN, 30])])).toBe(90);
  });
});

describe("task cancellation state", () => {
  const cancellingTask = {
    task_id: "task-cancelling",
    symbol: "BTCUSDT",
    output_language: "zh-CN" as const,
    status: "cancelled" as const,
    workflow_snapshot: {
      core_steps: [],
      role_profile_id: null,
      debate_rounds: 1,
      include_evaluator: true,
    },
    active_stage: "cancelling",
    stage_progress: {
      completed_stages: 0,
      total_stages: 1,
      current_index: 0,
      current_label: null,
      current_note: null,
      current_elapsed_ms: 0,
      completed_labels: [],
      degraded_labels: [],
      active_labels: [],
      current_started_at: null,
      last_completed_label: null,
    },
    report_id: null,
    error: null,
    created_at: "2026-08-04T00:00:00Z",
    updated_at: "2026-08-04T00:00:00Z",
    queued_at: null,
    started_at: "2026-08-04T00:00:00Z",
    finished_at: null,
    cancel_requested_at: "2026-08-04T00:01:00Z",
    restart_count: 0,
    queue_position: null,
    queue_capacity: 1,
    estimated_wait_seconds: null,
    risk_per_trade: null,
  };

  it("keeps an unfinished cancellation active until its terminal record is saved", () => {
    expect(isActiveTask(cancellingTask)).toBe(true);
    expect(toWorkspaceTaskStatus(cancellingTask)).toBe("cancelling");
    expect(
      isActiveTask({
        ...cancellingTask,
        finished_at: "2026-08-04T00:01:01Z",
        risk_per_trade: null,
      }),
    ).toBe(false);
  });
});

describe("resolveMarketAvailability", () => {
  it("prefers what the payload says", () => {
    expect(resolveMarketAvailability({ chartAvailable: true, detailAvailable: false, marketUnavailable: true })).toBe(
      true,
    );
    expect(resolveMarketAvailability({ chartAvailable: null, detailAvailable: false, marketUnavailable: null })).toBe(
      false,
    );
  });

  it("falls back to the diagnostics conclusion before any payload arrives", () => {
    // 诊断已判可用 = 现在是"加载中"，不是"未知"：面板不该再说"正在确认行情源"。
    expect(resolveMarketAvailability({ marketUnavailable: false })).toBe(true);
    expect(resolveMarketAvailability({ marketUnavailable: true })).toBe(false);
  });

  it("stays null only when there is no conclusion at all", () => {
    expect(resolveMarketAvailability({ marketUnavailable: null })).toBeNull();
  });
});

describe("shouldLoadReportDetail", () => {
  it("loads the selected report while its detail is still missing", () => {
    expect(
      shouldLoadReportDetail({
        selectedReportId: "rpt_1",
        hasDetail: false,
        needsRefresh: false,
        deletedReportIds: new Set(),
      }),
    ).toBe(true);
  });

  it("skips a report whose detail is already cached, and skips the empty selection", () => {
    expect(
      shouldLoadReportDetail({
        selectedReportId: "rpt_1",
        hasDetail: true,
        needsRefresh: false,
        deletedReportIds: new Set(),
      }),
    ).toBe(false);
    expect(
      shouldLoadReportDetail({
        selectedReportId: "",
        hasDetail: false,
        needsRefresh: false,
        deletedReportIds: new Set(),
      }),
    ).toBe(false);
  });

  it("re-reads a report whose cache the finished task invalidated", () => {
    // 任务落地后报告可能在原地更新，而列表里的 updated_at 未必已反映出来：这种情况必须显式重读。
    expect(
      shouldLoadReportDetail({
        selectedReportId: "rpt_1",
        hasDetail: true,
        needsRefresh: true,
        deletedReportIds: new Set(),
      }),
    ).toBe(true);
  });

  it("does not re-read a report the user just deleted", () => {
    // 删除会清掉详情缓存，"选中但无缓存"又成立；不排除已删除的 id 就会立刻复读并拿到 404。
    expect(
      shouldLoadReportDetail({
        selectedReportId: "rpt_1",
        hasDetail: false,
        needsRefresh: true,
        deletedReportIds: new Set(["rpt_1"]),
      }),
    ).toBe(false);
  });
});

describe("historyAnchor", () => {
  const anchor = { symbol: "BTCUSDT", timeframe: "1h", ts: "2026-07-19T00:00:00Z" };

  it("returns the oldest bar when it belongs to the current context", () => {
    expect(historyAnchor(anchor, { symbol: "BTCUSDT", timeframe: "1h" })).toBe(anchor.ts);
  });

  it("refuses an anchor from another context instead of asking for its history", () => {
    // 换周期那一瞬：`chart` 还是上一周期那一屏（1h 的最旧一根），而选中的周期已经是 4h。
    // 拿它当 endTime 会取回一段与新屏不相交的远古数据。
    expect(historyAnchor(anchor, { symbol: "BTCUSDT", timeframe: "4h" })).toBeNull();
    expect(historyAnchor(anchor, { symbol: "ETHUSDT", timeframe: "1h" })).toBeNull();
  });

  it('returns null before any data has landed ("not read", never "no earlier bars")', () => {
    expect(historyAnchor(null, { symbol: "BTCUSDT", timeframe: "1h" })).toBeNull();
  });
});

describe("realtimeMergeVerdict", () => {
  const bars = (timestamps: string[]) => timestamps.map((ts) => ({ ts }));
  const H1 = "2026-07-19T00:00:00Z";
  const H2 = "2026-07-19T01:00:00Z";
  const H3 = "2026-07-19T02:00:00Z";
  const H5 = "2026-07-19T04:00:00Z";
  /** 远到跨天——对账读的是库，多远都只是一次本地读，不存在"接出编造的连续"。 */
  const FAR = "2026-09-19T00:00:00Z";

  it("replaces the last bar when the event is that same bar", () => {
    expect(realtimeMergeVerdict(bars([H1, H2]), H2)).toBe("replace");
  });

  it("appends the next bar — and that covers the browsing case too", () => {
    // 浏览历史时也照收：视口由用户控制，数据不该因此停更（旧实现拿 `following` 当门，整条流被丢）。
    expect(realtimeMergeVerdict(bars([H1, H2]), H3)).toBe("append");
  });

  it("asks for a tail sync on any forward jump, however far", () => {
    // 跳格 = 窗口右端落后于库：短跳跃（短流中断、丢帧）与跨天（长时间断连）是同一种病，
    // 同一味药——对账读库，多远都只是一次本地读。
    expect(realtimeMergeVerdict(bars([H1, H2]), H5)).toBe("sync");
    expect(realtimeMergeVerdict(bars([H1, H2]), FAR)).toBe("sync");
  });

  it("treats a single-bar window as a jump, since no interval can be derived", () => {
    expect(realtimeMergeVerdict(bars([H1]), H3)).toBe("sync");
  });

  it("drops an event that sits behind the window's right end", () => {
    expect(realtimeMergeVerdict(bars([H1, H2]), H1)).toBe("drop");
  });
});

describe("liveFramePrice", () => {
  const ticker = (symbol: string, price: string): MarketStreamEvent => ({
    type: "ticker",
    symbol,
    price,
    change_24h: "1.5",
    event_at: "2026-09-25T00:00:00Z",
  });
  const kline = (symbol: string, close: string, timeframe = "1h"): MarketStreamEvent => ({
    type: "kline",
    symbol,
    timeframe,
    point: { ts: "2026-09-25T00:00:00Z", open: "100", high: "103", low: "99", close, volume: "10" },
    closed: false,
    event_at: "2026-09-25T00:00:01Z",
  });

  it("reads the price out of a ticker frame", () => {
    expect(liveFramePrice(ticker("BTCUSDT", "101.5"), "BTCUSDT")).toEqual({ symbol: "BTCUSDT", price: "101.5" });
  });

  it("reads it out of a K-line frame too — that is the same frame the candle is drawn from", () => {
    expect(liveFramePrice(kline("BTCUSDT", "102.5"), "BTCUSDT")).toEqual({ symbol: "BTCUSDT", price: "102.5" });
  });

  it("does not care about the timeframe — a price is a price", () => {
    // 换周期那一瞬的帧也照样是当下现价；周期只决定"哪一张图"，不决定"现在是几价"。
    expect(liveFramePrice(kline("BTCUSDT", "102.5", "4h"), "BTCUSDT")).toEqual({
      symbol: "BTCUSDT",
      price: "102.5",
    });
  });

  it("ignores frames of other symbols and frames that carry no price", () => {
    expect(liveFramePrice(ticker("ETHUSDT", "101"), "BTCUSDT")).toBeNull();
    expect(liveFramePrice(kline("ETHUSDT", "101"), "BTCUSDT")).toBeNull();
    expect(liveFramePrice({ type: "connection", status: "connected" }, "BTCUSDT")).toBeNull();
  });
});
