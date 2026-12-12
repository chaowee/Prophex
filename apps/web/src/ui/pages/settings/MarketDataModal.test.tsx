import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// 只替换五个请求函数：模块里的常量（根数上下界）与 `isMarketDownloadFinished` 保持真身，
// 否则测试断言的就不再是被测实现。mock 的包住在共享装置里（工厂被提升，不能闭包引用本文件的
// 顶层变量——见 `market-data-modal-test-harness` 的说明）。
vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./market-data-modal-test-harness")).marketDataModalActions,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { MarketDataModal } from "./MarketDataModal";
import {
  coverage,
  entry,
  flush,
  job,
  marketDataModalActions as actions,
  startButton,
  stubMarketDataModalActions,
} from "./market-data-modal-test-harness";

// `renderModal` 住在本文件（装置刻意不 import 组件——那会与这里的 `vi.mock` 工厂绕成环）。
function renderModal() {
  return render(<MarketDataModal open onOpenChange={vi.fn()} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  stubMarketDataModalActions();
});

describe("MarketDataModal", () => {
  it("says the coverage is still being confirmed instead of showing an empty conclusion", async () => {
    actions.loadMarketDataCoverage.mockReturnValue(new Promise(() => undefined));

    renderModal();

    expect(await screen.findByText("正在确认行情数据覆盖情况")).toBeTruthy();
    expect(screen.queryByText("自选中还没有交易对")).toBeNull();
  });

  it("says the running-download question went unanswered instead of showing nothing", async () => {
    // 问不到 ≠ 没有在跑：必须显式报出读取未果，不让用户误以为当前没有下载在跑。
    actions.loadActiveMarketDataDownload.mockRejectedValue(new Error("offline"));

    renderModal();

    expect(await screen.findByText(/这次没读到「有没有下载在跑」/)).toBeTruthy();
  });

  it("reports a failed check instead of claiming the watchlist is empty", async () => {
    actions.loadMarketDataCoverage.mockRejectedValue(
      new GatewayRequestError("行情源当前不可用。", { kind: "unknown", status: 503 }),
    );

    renderModal();

    expect(await screen.findByText("覆盖情况读取失败")).toBeTruthy();
    expect(screen.getByText("行情源当前不可用。")).toBeTruthy();
    expect(screen.queryByText("自选中还没有交易对")).toBeNull();

    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    fireEvent.click(screen.getByRole("button", { name: "检查" }));
    expect(await screen.findByText("BTCUSDT")).toBeTruthy();
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(2);
  });

  it("summarizes each symbol and never turns an unknown into a conclusion ", async () => {
    const span = {
      covered_from: 1_700_000_000_000,
      covered_to: 1_756_000_000_000,
      upstream_empty_bars: 0,
      earliest_known_epoch: null,
      window_depth: null,
    };
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          {
            timeframe: "1h",
            covered_from: null,
            covered_to: null,
            missing_bars: null,
            upstream_empty_bars: null,
            earliest_known_epoch: null,
            window_depth: null,
          },
          { timeframe: "4h", ...span, missing_bars: null },
        ],
      }),
      coverage({
        symbol: "ETHUSDT",
        file_bytes: 5_242_880,
        timeframes: [
          { timeframe: "1h", ...span, missing_bars: 0 },
          { timeframe: "4h", ...span, missing_bars: 40, earliest_known_epoch: 1_700_000_000_000 },
          { timeframe: "15m", ...span, missing_bars: 10 },
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("ETHUSDT");

    expect(screen.getByText((text) => text.includes("还没有库文件"))).toBeTruthy();
    expect(screen.queryByText((text) => /^库文件 0 B$/.test(text))).toBeNull();
    expect(screen.getByText((text) => text.includes("库文件 5.0 MB"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("1 个周期尚未下载"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("1 个周期无法判定"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("2/3 有缺口"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("共 50 根"))).toBeTruthy();
    expect(screen.getByText("尚未下载")).toBeTruthy();
    expect(screen.getByText((text) => text.includes("缺口无法判定"))).toBeTruthy();
    expect(screen.queryByText(/缺 0 根/)).toBeNull();
    expect(screen.getByText((text) => text.includes("账上完整"))).toBeTruthy();
    expect(screen.getAllByText((text) => text.includes("已到上游最早")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\d+ 个周期尚未确认上游起点/).length).toBeGreaterThan(0);
    const ethCard = screen.getByText("ETHUSDT").closest("details") as HTMLDetailsElement;
    expect(ethCard.textContent).not.toMatch(/:\d{2}:\d{2}/);
  });

  it("keeps unknowns ahead of holes and holes in descending order in the detail ", async () => {
    const span = {
      covered_from: 1_700_000_000_000,
      covered_to: 1_756_000_000_000,
      upstream_empty_bars: 0,
      earliest_known_epoch: null,
      window_depth: null,
    };
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          { timeframe: "1h", ...span, missing_bars: 0 },
          { timeframe: "4h", ...span, missing_bars: 0 },
        ],
      }),
      coverage({
        symbol: "SOLUSDT",
        timeframes: [
          { timeframe: "1h", ...span, missing_bars: 5 },
          {
            timeframe: "4h",
            covered_from: null,
            covered_to: null,
            missing_bars: null,
            upstream_empty_bars: null,
            earliest_known_epoch: null,
            window_depth: null,
          },
          { timeframe: "15m", ...span, missing_bars: null },
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("SOLUSDT");

    expect(screen.getByText((text) => text.includes("2/2 账上完整"))).toBeTruthy();
    const btcCard = screen.getByText("BTCUSDT").closest("details") as HTMLDetailsElement;
    expect(btcCard.textContent?.includes("有缺口")).toBe(false);
    const solCard = screen.getByText("SOLUSDT").closest("details") as HTMLDetailsElement;
    const labels = [...solCard.querySelectorAll(".settings-coverage-card__detail strong")]
      .map((node) => node.textContent)
      .filter((label) => label !== "上游起点");
    expect(labels).toEqual(["4小时", "15分", "1小时"]);
  });

  it("starts with no depth chosen and refuses to download until one is picked", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    renderModal();
    await screen.findByText("BTCUSDT");

    expect(screen.getByText("请选择下载深度。")).toBeTruthy();
    expect(screen.getByRole("radio", { name: "1 年" }).getAttribute("aria-checked")).toBe("false");
    expect(screen.getByRole("radio", { name: "全部" }).getAttribute("aria-checked")).toBe("false");
    expect(startButton().disabled).toBe(true);

    fireEvent.click(screen.getByRole("radio", { name: "自定义根数" }));
    expect(screen.getByText("请输入 2–1,000,000 之间的整数根数。")).toBeTruthy();
    expect(startButton().disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("根数"), { target: { value: "5000" } });
    expect(startButton().disabled).toBe(false);
  });

  it("starts a download for every listed symbol with the chosen depth", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage(), coverage({ symbol: "ETHUSDT" })]);
    renderModal();
    await screen.findByText("ETHUSDT");

    expect(screen.getByText("将对上列 2 个交易对 × 2 个周期（共 4 段）下载所选深度。")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());

    expect(actions.startMarketDataDownload).toHaveBeenCalledWith({
      symbols: ["BTCUSDT", "ETHUSDT"],
      timeframes: ["1h", "4h"],
      depth: { preset: "1y" },
    });
    await flush();
  });

  it("keeps the start button in the depth heading row and the sentence a plain paragraph", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    renderModal();
    await screen.findByText("BTCUSDT");

    const headingRow = screen.getByRole("heading", { name: "下载深度" }).parentElement as HTMLElement;
    expect(within(headingRow).getByRole("button", { name: "开始下载" })).toBeTruthy();
    expect(within(headingRow).queryByText(/将对上列/)).toBeNull();
    expect(screen.getByText("将对上列 1 个交易对 × 2 个周期（共 2 段）下载所选深度。")).toBeTruthy();
  });

  it("asks again on every open, so「这次没读到」still means 这次", async () => {
    actions.loadActiveMarketDataDownload.mockRejectedValue(new Error("gateway unreachable"));
    const { rerender } = render(<MarketDataModal open onOpenChange={vi.fn()} />);
    await screen.findByText(/这次没读到/);
    expect(actions.loadActiveMarketDataDownload).toHaveBeenCalledTimes(1);

    rerender(<MarketDataModal open={false} onOpenChange={vi.fn()} />);
    rerender(<MarketDataModal open onOpenChange={vi.fn()} />);
    await flush();

    expect(actions.loadActiveMarketDataDownload).toHaveBeenCalledTimes(2);
  });

  it("clears the depth selection when the dialog is closed", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    const onOpenChange = vi.fn();
    const { rerender } = render(<MarketDataModal open onOpenChange={onOpenChange} />);
    await screen.findByText("BTCUSDT");
    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    expect(startButton().disabled).toBe(false);

    rerender(<MarketDataModal open={false} onOpenChange={onOpenChange} />);
    rerender(<MarketDataModal open onOpenChange={onOpenChange} />);
    await flush();

    expect(screen.getByRole("radio", { name: "1 年" }).getAttribute("aria-checked")).toBe("false");
    expect(startButton().disabled).toBe(true);
  });

  it("refreshes coverage on reopen, shows derivatives warming phase, and avoids duplicate row for undownloaded probed timeframe", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          {
            timeframe: "4h",
            covered_from: null,
            covered_to: null,
            missing_bars: null,
            upstream_empty_bars: null,
            earliest_known_epoch: 1_750_000_000_000,
            window_depth: {
              requested_bars: 600,
              available_bars: 0,
              unreachable_bars: 200,
              upstream_empty_bars: 0,
            },
          },
        ],
      }),
    ]);
    actions.loadActiveMarketDataDownload.mockResolvedValue(
      job("running", [entry({ status: "done", fetched_bars: 50, missing_bars: 0 })], "dl_warm"),
    );

    const { rerender } = render(<MarketDataModal open onOpenChange={vi.fn()} />);
    await screen.findByText("BTCUSDT");
    expect(screen.getAllByText("4小时")).toHaveLength(1);
    expect(screen.getByText("正在采集衍生品数据")).toBeTruthy();
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(1);

    rerender(<MarketDataModal open={false} onOpenChange={vi.fn()} />);
    rerender(<MarketDataModal open onOpenChange={vi.fn()} />);
    await flush();
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(2);
  });

  it("supports single-symbol scope and defaults extended timeframes to core warmup tier", async () => {
    const tf = (timeframe: string) => ({
      timeframe,
      covered_from: null,
      covered_to: null,
      missing_bars: null,
      upstream_empty_bars: null,
      earliest_known_epoch: null,
      window_depth: null,
    });
    const fullTimeframes = ["15m", "30m", "1h", "4h", "1d", "1w"].map(tf);
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({ symbol: "BTCUSDT", timeframes: fullTimeframes }),
      coverage({ symbol: "ETHUSDT", timeframes: fullTimeframes }),
    ]);

    render(<MarketDataModal open onOpenChange={vi.fn()} focusSymbol="ETHUSDT" initialScope="focus" />);
    await screen.findByText("ETHUSDT");

    expect(screen.getByRole("radio", { name: "仅 ETHUSDT" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: "常用大周期" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("将仅对 ETHUSDT × 4 个周期（共 4 段）下载所选深度。")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());
    expect(actions.startMarketDataDownload).toHaveBeenCalledWith({
      symbols: ["ETHUSDT"],
      timeframes: ["1h", "4h", "1d", "1w"],
      depth: { preset: "1y" },
    });
    await flush();
  });

  it("switches to all timeframes when requested on extended coverage", async () => {
    const tf = (timeframe: string) => ({
      timeframe,
      covered_from: null,
      covered_to: null,
      missing_bars: null,
      upstream_empty_bars: null,
      earliest_known_epoch: null,
      window_depth: null,
    });
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({ symbol: "BTCUSDT", timeframes: ["15m", "1h", "4h", "1d"].map(tf) }),
    ]);

    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "全部周期" }));
    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());
    expect(actions.startMarketDataDownload).toHaveBeenCalledWith({
      symbols: ["BTCUSDT"],
      timeframes: ["15m", "1h", "4h", "1d"],
      depth: { preset: "1y" },
    });
    await flush();
  });
});
