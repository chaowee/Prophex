import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// 与主测试文件同一套装置：只替换请求函数（见 `market-data-modal-test-harness`）。
vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./market-data-modal-test-harness")).marketDataModalActions,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { MarketDataModal } from "./MarketDataModal";
import {
  coverage,
  coverageEntry,
  marketDataModalActions as actions,
  stubMarketDataModalActions,
} from "./market-data-modal-test-harness";

/**
 * 「重探上游起点」：逐周期问一次上游，进度与"没问到几个"都必须是真的。
 *
 * 这一族的判据落在三件事上：**逐个周期**发起（不是一次问完）、**如实计数**（`probed=false`
 * 是"没问到"，不翻译成"上游没有更旧的"）、跑完**重读覆盖**（上游起点那一列可能刚变）。
 */

function renderModal() {
  return render(<MarketDataModal open onOpenChange={vi.fn()} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  stubMarketDataModalActions();
});

describe("重探上游起点", () => {
  it("asks one period at a time and reports how many keys answered", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          coverageEntry({ timeframe: "1h", covered_from: 1, covered_to: 2, missing_bars: 0 }),
          coverageEntry({ timeframe: "4h", covered_from: 1, covered_to: 2, missing_bars: 0 }),
        ],
      }),
    ]);
    // 第二次问（4h）没问到：结果那一行必须把"1 个没问到"说出来，而不是报成全部完成。
    actions.probeMarketDataEarliestKnown
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        probed: true,
        probed_earliest_epoch: 1_502_668_800_000,
        earliest_known_epoch: 1_502_668_800_000,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "4h",
        probed: false,
        probed_earliest_epoch: null,
        earliest_known_epoch: null,
      });

    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "重探上游起点" }));

    expect(await screen.findByText(/重探完成：问到 1\/2 个/)).toBeTruthy();
    // 逐个问：两个周期各一次，按覆盖表里的顺序。
    expect(actions.probeMarketDataEarliestKnown).toHaveBeenNthCalledWith(
      1,
      { symbol: "BTCUSDT", timeframe: "1h" },
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(actions.probeMarketDataEarliestKnown).toHaveBeenNthCalledWith(
      2,
      { symbol: "BTCUSDT", timeframe: "4h" },
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    // 跑完重读覆盖（上游起点可能刚变）：打开时 1 次 + 跑完 1 次。
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(2);
  });

  it("says every key answered when none missed, and keeps the button usable again", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    // 两个周期都用默认答复（"问到了"）。

    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "重探上游起点" }));

    expect(await screen.findByText("重探完成：2/2 个周期都问到了")).toBeTruthy();
    // 跑完之后按钮回到可点（一次只跑一个交易对，但不是"跑过一次就锁死"）。
    expect((screen.getByRole("button", { name: "重探上游起点" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("stops probing remaining timeframes immediately when upstream returns HTTP 503 block", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          coverageEntry({ timeframe: "1h", covered_from: 1, covered_to: 2, missing_bars: 0 }),
          coverageEntry({ timeframe: "4h", covered_from: 1, covered_to: 2, missing_bars: 0 }),
        ],
      }),
    ]);
    actions.probeMarketDataEarliestKnown.mockRejectedValueOnce(
      new GatewayRequestError("当前网络出口地区受 Binance 限制（HTTP 451），请将代理切换至非受限地区后重试。", {
        status: 503,
        kind: "server",
      }),
    );

    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "重探上游起点" }));

    expect(await screen.findByText(/HTTP 451/)).toBeTruthy();
    expect(actions.probeMarketDataEarliestKnown).toHaveBeenCalledTimes(1);
  });
});
