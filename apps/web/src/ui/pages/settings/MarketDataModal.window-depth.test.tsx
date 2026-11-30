import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// 与主测试文件同一套装置：只替换五个请求函数（见 `market-data-modal-test-harness`）。
vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./market-data-modal-test-harness")).marketDataModalActions,
}));

import { MarketDataModal } from "./MarketDataModal";
import {
  coverage,
  coverageEntry,
  marketDataModalActions as actions,
  stubMarketDataModalActions,
  windowDepth,
} from "./market-data-modal-test-harness";

/**
 * 覆盖检查屏的分析窗口读数：1w 这种周期**账上不缺却永远够不上 600 根的窗口**。
 *
 * 这一族钉的是"同一份台账在两处给不同的数不是矛盾"：跨度之内缺 0 根（`missing_bars = 0`，
 * 真话）与够不上分析窗口（`unreachable_bars > 0`，也是真话）必须同时说得出来——
 * 它被归进「账上完整」聚合，用户根本看不到那条腿的真实处境。
 */

const WEEK_START_EPOCH = 1_567_382_400_000; // 2019-09-02（库里最旧的一根，也是上游最早一根）
const WEEK_END_EPOCH = 1_790_553_600_000; // 2026-09-28（库里最新的一根）
const OLDER_UPSTREAM_EPOCH = 1_502_668_800_000; // 2017-08-14（假想：上游其实还有更早的）

// `renderModal` 住在本文件（装置刻意不 import 组件——那会与这里的 `vi.mock` 工厂绕成环）。
function renderModal() {
  return render(<MarketDataModal open onOpenChange={vi.fn()} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  stubMarketDataModalActions();
});

describe("覆盖检查的分析窗口读数", () => {
  it("gives a window-capped period its own row instead of burying it in 账上完整", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          coverageEntry({
            timeframe: "1w",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: WEEK_START_EPOCH,
            window_depth: windowDepth({
              requested_bars: 600,
              available_bars: 370,
              unreachable_bars: 230,
            }),
          }),
          coverageEntry({
            timeframe: "1h",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: WEEK_START_EPOCH,
            window_depth: windowDepth(),
          }),
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("BTCUSDT");

    expect(screen.getByText((text) => text.includes("1 个周期够不上分析窗口"))).toBeTruthy();
    // 行上的那句账只说窗口口径：日期不复述（跨度行里已经在）——"已到上游最早"就够了。
    expect(screen.getByText((text) => text.includes("分析窗口 600 根，实得 370 根（已到上游最早）"))).toBeTruthy();
    // 「账上完整」只说真的完整的那条周期：1w 出现在里面就是自相矛盾。
    const healthyRow = screen.getByText("账上完整").parentElement as HTMLElement;
    expect(healthyRow.textContent).toContain("1小时");
    expect(healthyRow.textContent).not.toContain("1周");
  });

  it("stays silent about the window when it is reachable or undetermined", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          // 窗口够用（不可及 0）：没有话说。
          coverageEntry({
            timeframe: "1h",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: WEEK_START_EPOCH,
            window_depth: windowDepth(),
          }),
          // 没有台账：`window_depth = null` 是"无法判定"，不许读成"窗口够用"。
          coverageEntry({ timeframe: "4h" }),
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("BTCUSDT");

    expect(screen.queryByText((text) => text.includes("分析窗口"))).toBeNull();
    expect(screen.queryByText((text) => text.includes("够不上分析窗口"))).toBeNull();
    // 无法判定的那一行照旧只说自己的三态，不替窗口下结论。
    expect(screen.getByText("尚未下载")).toBeTruthy();
  });

  it("points at the older history upstream still has, without repeating it per row", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          // 1h：窗口够得上，但库从 2019-09 起、上游最早到 2017-08——两年历史还能下载回来。
          coverageEntry({
            timeframe: "1h",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: OLDER_UPSTREAM_EPOCH,
            window_depth: windowDepth(),
          }),
          // 1w：窗口够不上，且上游还有更早的 ⇒ 行上那句账带上起点，不进聚合行（不重复说）。
          coverageEntry({
            timeframe: "1w",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: OLDER_UPSTREAM_EPOCH,
            window_depth: windowDepth({
              requested_bars: 600,
              available_bars: 370,
              unreachable_bars: 123,
            }),
          }),
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("BTCUSDT");

    expect(screen.getByText((text) => text.includes("1 个周期上游还有更早的"))).toBeTruthy();
    expect(
      screen.getByText((text) => text.includes("分析窗口 600 根，实得 370 根（上游始于 2017-08-14）")),
    ).toBeTruthy();
    const olderRow = screen.getByText("上游还有更早的").parentElement as HTMLElement;
    expect(olderRow.textContent).toContain("1小时");
    expect(olderRow.textContent).not.toContain("1周");
  });
});
