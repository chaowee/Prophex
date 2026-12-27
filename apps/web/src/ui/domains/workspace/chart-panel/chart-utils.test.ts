import { describe, expect, it } from "vitest";
import { MARKET_UNAVAILABLE_NOTICE } from "@/ui/lib/market-notices";
import {
  buildEmptyState,
  getPricePrecision,
  getStatusTone,
  normalizeChartPoints,
  priceDecimalsOf,
  parseTimeframeMs,
  resolveChartModeBadge,
  toKLinePeriod,
} from "./chart-utils";

const EMPTY_BASE = {
  dataIsStale: false,
  isLoading: false,
  parsedCount: 0,
  resolvedTimeframeLabel: "1h",
  statusMessage: null,
};

describe("chart utilities", () => {
  it("normalizes valid OHLC points and maps timeframe periods", () => {
    expect(
      normalizeChartPoints([
        { ts: "2026-07-18T01:00:00Z", open: "100", high: "102", low: "99", close: "101", volume: "1" },
      ]),
    ).toHaveLength(1);
    expect(toKLinePeriod("4h")).toEqual({ type: "hour", span: 4 });
  });

  it("sorts timestamps and keeps the newest value for a streamed candle", () => {
    const points = normalizeChartPoints([
      { ts: "2026-07-18T02:00:00Z", open: "102", high: "103", low: "101", close: "102", volume: "1" },
      { ts: "2026-07-18T01:00:00Z", open: "100", high: "102", low: "99", close: "101", volume: "1" },
      { ts: "2026-07-18T02:00:00Z", open: "102", high: "104", low: "101", close: "103", volume: "2" },
    ]);

    expect(points.map((point) => point.close)).toEqual([101, 103]);
  });

  it("reads price precision from the newest bars only, not from the whole window", () => {
    // 精度是交易对的属性、不是这一屏的属性：只看最后 200 根，长窗口上不再全量 flatMap + split。
    const point = (index: number, close: string) => ({
      ts: new Date(Date.UTC(2026, 0, 1, index)).toISOString(),
      open: "1",
      high: "1",
      low: "1",
      close,
      volume: "1",
    });
    const staleTail = Array.from({ length: 300 }, (_, index) => point(index, index < 10 ? "1.000001" : "1.5"));

    expect(getPricePrecision(staleTail)).toBe(2);
    expect(getPricePrecision(staleTail.slice(-10))).toBe(2);
    expect(getPricePrecision([...staleTail.slice(0, 299), point(299, "1.123456")])).toBe(6);
  });

  it("量价的小数位时字符串与数字走同一把尺子", () => {
    // 从前价格轴读字符串、图层标签读数字，而数字落进科学计数法时按小数点切不出小数位：
    // 同一个价在轴上印 8 位、在标签上印 `0.00`。
    expect(priceDecimalsOf("0.00000012")).toBe(8);
    expect(priceDecimalsOf(0.00000012)).toBe(8);
    expect(priceDecimalsOf("1.2")).toBe(2);
    expect(priceDecimalsOf(1.2)).toBe(2);
    expect(priceDecimalsOf(12345.678)).toBe(3);
    expect(priceDecimalsOf(1e-5)).toBe(5);
    // 坏值不许把读数带成 NaN：空串与 `n/a` 一律按最保守的 2 位。
    expect(priceDecimalsOf("")).toBe(2);
    expect(priceDecimalsOf("n/a")).toBe(2);
    expect(priceDecimalsOf(undefined)).toBe(2);
  });
});

describe("timeframe parsing", () => {
  // 界面上的 11 档（`pages/workspace/constants.ts` 的 TIMEFRAME_OPTIONS）：**每一档都要认得出**，
  // 因为 `toKLinePeriod` 认不出会当场抛——漏一档就是图表当场炸，而不是静默画成周线。
  const TIMEFRAMES = ["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"];

  it("认得出界面上的每一档周期", () => {
    for (const timeframe of TIMEFRAMES) {
      expect(() => toKLinePeriod(timeframe)).not.toThrow();
      expect(parseTimeframeMs(timeframe)).toBeGreaterThan(0);
    }
    expect(toKLinePeriod("1w")).toEqual({ type: "week", span: 1 });
    expect(toKLinePeriod("15m")).toEqual({ type: "minute", span: 15 });
    expect(parseTimeframeMs("1h")).toBe(3_600_000);
    expect(parseTimeframeMs("1w")).toBe(604_800_000);
  });

  it("认不出的周期**当场抛**，不静默兜底成周线", () => {
    // 从前这里兜底成 `week`：加一档 `1M` 时界面按钮写着「1月」、图上画的是周线，没有任何地方
    // 说得出这件事；`parseTimeframeMs` 则退成 `null`（复制图层的偏移要能退到保守值）。
    expect(() => toKLinePeriod("1M")).toThrow(/unsupported timeframe/);
    expect(() => toKLinePeriod("")).toThrow(/unsupported timeframe/);
    expect(parseTimeframeMs("1M")).toBeNull();
    expect(parseTimeframeMs("")).toBeNull();
  });
});

describe("market availability states", () => {
  it("says it is still confirming the source instead of promising a chart", () => {
    // 首次进入时诊断与图表请求都还在飞，两者可能双双超时：此时说「正在加载图表」
    // 是在承诺一张图，随后只能整块撤回。未知就如实说未知。
    const state = buildEmptyState({ ...EMPTY_BASE, isLoading: true, marketAvailable: null });

    expect(state?.title).toBe("正在确认行情源");
    expect(state?.detail).toBeNull();
    expect(state?.tone).toBe("muted");
  });

  it("keeps the unknown state even while a request is in flight", () => {
    // 未知优先于"加载中"：这一条正是回退就变红的那条护栏。
    const unknown = buildEmptyState({ ...EMPTY_BASE, isLoading: true, marketAvailable: null });
    const loading = buildEmptyState({ ...EMPTY_BASE, isLoading: true, marketAvailable: true });

    expect(unknown?.title).not.toBe(loading?.title);
    expect(loading?.title).toBe("正在加载图表");
  });

  it("uses the empty-period wording only when the live source is available", () => {
    const state = buildEmptyState({ ...EMPTY_BASE, dataSource: "live", marketAvailable: true });

    expect(state?.title).toBe("暂无 K 线数据");
    expect(state?.tone).toBe("muted");
  });

  it('says "not read this time" when the request failed, even though the window is empty', () => {
    // 「这次没取到」与「该周期确实没有行情」是两件事：前者不许被后者说成一句结论。
    const failed = buildEmptyState({
      ...EMPTY_BASE,
      dataSource: "live",
      marketAvailable: true,
      loadFailed: true,
      statusMessage: "K 线这次没取到。",
    });

    expect(failed?.title).toBe("这次没读到 K 线");
    expect(failed?.tone).toBe("error");
    expect(failed?.detail).toContain("没取到");
  });

  it("does not read the backend's status sentence as a failed request", () => {
    // 失败与"正常状态串"共用过一条通道，这条就是分开它们的护栏：把 statusMessage 当失败判据，
    // 这里会红——只有独立旗标算失败。
    const state = buildEmptyState({
      ...EMPTY_BASE,
      dataSource: "live",
      marketAvailable: true,
      statusMessage: "实时行情连接正常。",
    });

    expect(state?.title).toBe("暂无 K 线数据");
    expect(state?.tone).toBe("muted");
  });

  it("reports a cached snapshot as a degraded-but-usable state, not an error", () => {
    const state = buildEmptyState({
      ...EMPTY_BASE,
      dataSource: "cached",
      marketAvailable: false,
      statusMessage: "snapshot fallback",
    });

    expect(state?.title).toBe("实时行情暂不可用");
    expect(state?.detail).toBe("snapshot fallback");
    expect(state?.tone).toBe("warning");
  });

  it("reports an unavailable source with an actionable message and error tone", () => {
    const state = buildEmptyState({
      ...EMPTY_BASE,
      dataSource: "unavailable",
      marketAvailable: false,
    });

    // 措辞来自单一来源：工作台离线卡用的是同一份常量，改一处两边同时变。
    expect(state?.title).toBe(MARKET_UNAVAILABLE_NOTICE.title);
    expect(state?.detail).toBe(MARKET_UNAVAILABLE_NOTICE.detail);
    expect(state?.detail).toContain("网关");
    expect(state?.tone).toBe("error");
  });

  it("keeps cached as warning even though its live source is unavailable", () => {
    expect(getStatusTone("cached", false, true)).toBe("warning");
    expect(getStatusTone("unavailable", false, true)).toBe("error");
    expect(getStatusTone("live", true, true)).toBe("accent");
    expect(getStatusTone("live", true, false)).toBe("muted");
  });

  it("suppresses duplicate persistent source badges when the top toolbar owns freshness, while keeping live staleness", () => {
    expect(
      resolveChartModeBadge({
        streamStatusLabel: "实时流",
        streamIsStale: false,
        streamDelaySeconds: 0,
        isLoading: false,
        dataSource: "cached",
        marketAvailable: false,
        hasData: true,
        suppressPersistentSourceBadge: true,
      }),
    ).toEqual({ label: "实时流", tone: "accent" });

    expect(
      resolveChartModeBadge({
        streamStatusLabel: "实时流",
        streamIsStale: true,
        streamDelaySeconds: 15,
        isLoading: false,
        dataSource: "live",
        marketAvailable: true,
        hasData: true,
        suppressPersistentSourceBadge: true,
      }),
    ).toEqual({ label: "已 15s 没收到新推送", tone: "warning" });
  });
});
