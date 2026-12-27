import { describe, expect, it } from "vitest";

import { PLAN_BOX_BARS, planBoxHorizontalBounds, planBoxPoints, planBoxPreviews } from "./chart-plan-box";
import { suggestionKeyOf } from "./chart-suggestion-key";
import type { ParsedChartPoint, ReportChartSuggestion } from "./chart-types";

const T0 = Date.parse("2026-07-19T00:00:00Z");

function points(rows: number): ParsedChartPoint[] {
  return Array.from({ length: rows }, (_, index) => ({
    ts: new Date(T0 + index * 3_600_000).toISOString(),
    time: T0 + index * 3_600_000,
    open: 100,
    high: 101,
    low: 99,
    close: 100,
    volume: 10,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }));
}

/**
 * 锚点时间是**报告落库那一刻的墙钟**（网关写的是 `report.updated_at`），带微秒、不与整点
 * 对齐——第 5 根之后 17 分 3 秒。夹具此前手工对齐到 K 线时刻，于是"时间逐毫秒相等"那条
 * **死支**被当成了主路径（真数据下它永不命中），掩盖了"框恒挂最右一根"。这里保持真实形状。
 */
const REPORT_SAVED_AT = T0 + 5 * 3_600_000 + 17 * 60_000 + 3_000 + 421;

function suggestion(
  kind: ReportChartSuggestion["kind"],
  options: {
    key?: string;
    price?: string;
    time?: number;
    reportId?: string;
    side?: ReportChartSuggestion["side"];
  } = {},
): ReportChartSuggestion {
  return {
    report_id: options.reportId ?? "report-1",
    suggestion_key: options.key ?? `${kind}-1`,
    symbol: "BTCUSDT",
    report_version: "1",
    kind,
    // 默认归多头：方案的判据是"同一个方向的三条"，这条夹具下的 trio 恰好都是它。
    side: options.side ?? "long",
    object_kind: "horizontal_line",
    anchors: [
      {
        time: new Date(options.time ?? REPORT_SAVED_AT).toISOString(),
        price: options.price ?? "100",
      },
    ],
    style: { line: { color: "#111" } },
    note: null,
    raw_value: { price: options.price ?? "100" },
    status: "pending",
    created_at: "2026-07-19T00:00:00Z",
    updated_at: "2026-07-19T00:00:00Z",
  };
}

const trio = [
  suggestion("entry", { price: "100" }),
  suggestion("invalidation", { price: "95" }),
  suggestion("target", { price: "110" }),
];

describe("plan box previews", () => {
  it("merges the entry / invalidation / target trio into one box", () => {
    const { previews, consumedKeys } = planBoxPreviews(trio, points(20));

    expect(previews).toHaveLength(1);
    const [box] = previews;
    if (!box) throw new Error("这条用例期望有一个框");
    expect(box.entry).toBe("100");
    expect(box.invalidation).toBe("95");
    expect(box.target).toBe("110");
    // 合并掉的那三条**不再各画一条横线**：框的 x 是投射出来的，与那三条并不重合，
    // 两条路一起画就是同一件事在图上说了两遍。
    expect(consumedKeys).toEqual(new Set(["report-1:entry-1", "report-1:invalidation-1", "report-1:target-1"]));
  });

  it("draws the selected plan's box when its trio comes first", () => {
    // 选中方案优先：同一 report+side 桶里先出现的那三条决定框的价位。
    const selectedPlan = [
      suggestion("entry", { key: "plan_box:report-1:long_trend:entry", price: "101" }),
      suggestion("invalidation", { key: "plan_box:report-1:long_trend:invalidation", price: "95" }),
      suggestion("target", { key: "plan_box:report-1:long_trend:target", price: "120" }),
    ];

    const { previews } = planBoxPreviews([...selectedPlan, ...trio], points(20));

    expect(previews).toHaveLength(1);
    expect(previews[0]?.entry).toBe("101");
    expect(previews[0]?.invalidation).toBe("95");
    expect(previews[0]?.target).toBe("120");
  });

  it("draws nothing when one of the three is missing", () => {
    // 缺一条就不画框、也**不拿别的价位数顶上**：那时候退回三条横线是既有行为。
    for (const missing of ["entry", "invalidation", "target"] as const) {
      const { previews, consumedKeys } = planBoxPreviews(
        trio.filter((item) => item.kind !== missing),
        points(20),
      );
      expect(previews).toEqual([]);
      expect(consumedKeys.size).toBe(0);
    }
  });

  it("needs a readable price for all three", () => {
    // `raw_value.price` 是字符串：读不出数的那一条不算"齐全"——画出来的框会是一堆 NaN。
    const broken = [
      suggestion("entry", { price: "" }),
      suggestion("invalidation", { price: "95" }),
      suggestion("target", { price: "110" }),
    ];

    expect(planBoxPreviews(broken, points(20)).previews).toEqual([]);
  });

  it("keeps one box per report", () => {
    const two = [
      ...trio,
      suggestion("entry", { key: "entry-2", reportId: "report-2", price: "200" }),
      suggestion("invalidation", { key: "invalidation-2", reportId: "report-2", price: "190" }),
      suggestion("target", { key: "target-2", reportId: "report-2", price: "230" }),
    ];

    const { previews } = planBoxPreviews(two, points(20));

    expect(previews.map((box) => box.reportId).sort()).toEqual(["report-1", "report-2"]);
  });

  it("keeps one box per side: 同一份报告的多头与空头各画各的", () => {
    // 按报告分组时两套计划会挤进同一个框，而 `firstPriced` 只挑得出第一条——另一套的三个
    // 价位既不上图也不报错。分组键因此是**报告 + 方向**。
    const twoSided = [
      ...trio,
      suggestion("entry", { key: "short-entry", price: "104", side: "short" }),
      suggestion("invalidation", { key: "short-invalidation", price: "108", side: "short" }),
      suggestion("target", { key: "short-target", price: "90", side: "short" }),
    ];

    const { previews, consumedKeys } = planBoxPreviews(twoSided, points(20));

    expect(previews.map((box) => box.side).sort()).toEqual(["long", "short"]);
    const short = previews.find((box) => box.side === "short");
    expect(short?.entry).toBe("104");
    expect(short?.invalidation).toBe("108");
    expect(short?.target).toBe("90");
    expect(consumedKeys.size).toBe(6);
  });

  it("draws no box for a plan whose side is none", () => {
    // 没有方向的入场归不进任何一套计划：那时三条各画各的横线，不合成框。
    const unsided = [
      suggestion("entry", { price: "100", side: "none" }),
      suggestion("invalidation", { price: "95", side: "none" }),
      suggestion("target", { price: "110", side: "none" }),
    ];

    const { previews, consumedKeys } = planBoxPreviews(unsided, points(20));

    expect(previews).toEqual([]);
    expect(consumedKeys.size).toBe(0);
  });

  it("projects the box a fixed number of bars to the right of the report bar", () => {
    const { previews } = planBoxPreviews(trio, points(20));
    const [box] = previews;
    if (!box) throw new Error("这条用例期望有一个框");

    // 报告存于第 5 根之后 17 分（**不对齐**）：落在"不晚于它的最后一根"= 第 5 根；
    // 宽度不写在这里，由 overlay 在渲染期按每根像素宽投射 `PLAN_BOX_BARS` 根。
    expect(box.leftIndex).toBe(5);
  });

  it("starts at the newest bar that is not later than the report time", () => {
    // 报告存于第 7 根开盘之前：它落在第 6 根上（不晚于它的最后一根），不是第 7 根。
    const late = [suggestion("entry", { price: "100", time: T0 + 7 * 3_600_000 - 1 })];
    const { previews } = planBoxPreviews(
      [...late, suggestion("invalidation", { price: "95" }), suggestion("target", { price: "110" })],
      points(20),
    );
    const [box] = previews;
    if (!box) throw new Error("这条用例期望有一个框");

    expect(box.leftIndex).toBe(6);
  });

  it("draws no box when the report bar has scrolled out to the left", () => {
    // 用户在往回翻历史：报告那一根在窗口第一根**之前**。那时整框不画——它本来也在屏外，
    // 而把它安到第一根上是编出来的位置（此前它会挂到最右一根上，跑到屏外右侧）。
    const { previews } = planBoxPreviews(trio, points(20).slice(6));
    expect(previews).toEqual([]);
  });

  it("returns no box without candles", () => {
    expect(planBoxPreviews(trio, []).previews).toEqual([]);
  });

  it("orders the points as [entry, target, invalidation] so the rect spans right", () => {
    const [box] = planBoxPreviews(trio, points(20)).previews;
    if (!box) throw new Error("这条用例期望有一个框");
    const [entry, target, invalidation] = planBoxPoints(box);

    // 顺序是画法的契约（`riskRewardFigures` 读 [入场, 目标, 止损]，左端取 min(x)、右端取 max(x)）：
    // 目标在第二位、三条同一时刻（报告时点）——右端由 overlay 投射。
    expect(entry).toEqual({ timestamp: box.leftTime, value: 100 });
    expect(target).toEqual({ timestamp: box.leftTime, value: 110 });
    expect(invalidation).toEqual({ timestamp: box.leftTime, value: 95 });
  });

  it("projects the width from the bar space so a stored object draws the same box", () => {
    // 预览的三个点已经分开；**存下来的对象**三个锚点同一时刻（x 相同）。同一个渲染期投射
    // 让两条路得到同一个框——这正是消掉"预览形状 ≠ 接受后形状"的那一步。
    const coTimed = [
      { x: 200, y: 100 },
      { x: 200, y: 40 },
      { x: 200, y: 160 },
    ];

    const bounds = planBoxHorizontalBounds(coTimed, 8, { width: 900, height: 300 });

    expect(bounds).toEqual({ left: 200, right: 200 + PLAN_BOX_BARS * 8 });
  });

  it("pulls the right end back to the canvas edge when the projection does not fit", () => {
    // 屏幕装不下时越出的部分会被画布裁掉，右端那三个标签（目标 / 止损 / 盈亏比）就看不见了。
    // 收进右缘之后标签始终在屏内——代价是宽度不再代表 16 根。
    const bounds = planBoxHorizontalBounds(
      [
        { x: 40, y: 100 },
        { x: 900, y: 40 },
        { x: 40, y: 160 },
      ],
      8,
      { width: 320, height: 300 },
    );

    expect(bounds?.left).toBe(40);
    expect(bounds?.right).toBe(318);
  });

  it("never returns a zero-width frame", () => {
    // 零宽的框在图上什么都看不见，而"看不见的框"与"没画框"是两件事。
    const bounds = planBoxHorizontalBounds([{ x: 200, y: 10 }], 0, { width: 900, height: 300 });

    expect(bounds).toEqual({ left: 200, right: 201 });
    expect(planBoxHorizontalBounds([], 8, undefined)).toBeNull();
  });

  it("leaves the key shape to one place", () => {
    // 预览 id 的键与"哪三条被合并掉了"必须同一个写法：两处各拼一遍，表现是框画出来了
    // 而那三条横线也还在（或者反过来，三条横线没了、框也没画）。
    const [entry] = trio;
    if (!entry) throw new Error("夹具少了入场那一条");
    expect(suggestionKeyOf(entry)).toBe("report-1:entry-1");
  });
});
