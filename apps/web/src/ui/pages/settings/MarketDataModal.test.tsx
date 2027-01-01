import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// 只替换请求函数：模块里的常量（根数上下界）与 `isMarketDownloadFinished` 保持真身，
// 否则测试断言的就不再是被测实现。
vi.mock("@/ui/domains/settings/market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/domains/settings/market-data-client")>()),
  ...(await import("./market-data-modal-test-harness")).marketDataModalActions,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { MarketDataModal } from "./MarketDataModal";
import {
  coverage,
  coverageEntry,
  entry,
  flush,
  job,
  marketDataModalActions as actions,
  startButton,
  storageReport,
  storeEntry,
  stubMarketDataModalActions,
  windowDepth,
} from "./market-data-modal-test-harness";

const WEEK_START_EPOCH = 1_567_382_400_000;
const WEEK_END_EPOCH = 1_790_553_600_000;
const OLDER_UPSTREAM_EPOCH = 1_502_668_800_000;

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

describe("MarketDataModal download progress and adoption", () => {
  it("shows progress while a download runs and cancels it by job id", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    actions.startMarketDataDownload.mockResolvedValue(
      job("running", [
        entry({ status: "done", fetched_bars: 500, missing_bars: 0 }),
        entry({ timeframe: "4h", status: "running", missing_bars: 120 }),
      ]),
    );
    actions.cancelMarketDataDownload.mockResolvedValue(
      job("cancelled", [entry({ status: "done", fetched_bars: 500 }), entry({ timeframe: "4h", status: "failed" })]),
    );
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "全部" }));
    fireEvent.click(startButton());

    expect(await screen.findByText("下载中")).toBeTruthy();
    expect(screen.getByText("1 / 2")).toBeTruthy();
    expect(screen.getByText("500 根")).toBeTruthy();
    expect(screen.getByText("120 根")).toBeTruthy();
    expect(screen.getByText("BTCUSDT · 4小时")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "取消下载" }));
    expect(actions.cancelMarketDataDownload).toHaveBeenCalledWith("dl_1");
    expect(await screen.findByText("已取消")).toBeTruthy();
    expect((screen.getByRole("button", { name: "取消下载" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("explains that the cancel is only a request, and only once one was requested", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    actions.startMarketDataDownload.mockResolvedValue(job("running", [entry()]));
    actions.cancelMarketDataDownload.mockResolvedValue(job("running", [entry()]));
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());
    expect(await screen.findByText("下载中")).toBeTruthy();
    expect(screen.queryByText(/取消已请求/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "取消下载" }));
    expect(actions.cancelMarketDataDownload).toHaveBeenCalledWith("dl_1");
    expect(await screen.findByText(/取消已请求/)).toBeTruthy();
  });

  it("drops the pending-cancel note once the job reaches a terminal state", async () => {
    vi.useFakeTimers();
    try {
      actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
      actions.startMarketDataDownload.mockResolvedValue(job("running", [entry()]));
      actions.cancelMarketDataDownload.mockResolvedValue(job("running", [entry()]));
      actions.loadMarketDataDownload.mockResolvedValue(job("cancelled", [entry({ status: "failed" })]));
      renderModal();
      await flush();
      await flush();

      fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
      fireEvent.click(startButton());
      await flush();
      fireEvent.click(screen.getByRole("button", { name: "取消下载" }));
      await flush();
      expect(screen.getByText(/取消已请求/)).toBeTruthy();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });

      expect(screen.getByText("已取消")).toBeTruthy();
      expect(screen.queryByText(/取消已请求/)).toBeNull();
      expect(screen.getByText(/任务已结束/)).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("polls a running download until the gateway reports it finished", async () => {
    vi.useFakeTimers();
    try {
      actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
      actions.startMarketDataDownload.mockResolvedValue(job("running", [entry()]));
      actions.loadMarketDataDownload.mockResolvedValue(job("done", [entry({ status: "done", fetched_bars: 42 })]));
      renderModal();
      await flush();
      await flush();

      fireEvent.click(screen.getByRole("radio", { name: "3 年" }));
      fireEvent.click(startButton());
      await flush();
      expect(screen.getByText("下载中")).toBeTruthy();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });

      expect(actions.loadMarketDataDownload).toHaveBeenCalledWith(
        "dl_1",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      );
      expect(screen.getByText("已完成")).toBeTruthy();
      expect(screen.getByText("42 根")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the upstream's own error text for a failed segment", async () => {
    const upstream = "Binance klines rejected the request: HTTP 451 Unavailable For Legal Reasons";
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    actions.startMarketDataDownload.mockResolvedValue(
      job("failed", [entry({ status: "failed", error: upstream, missing_bars: 120 })]),
    );
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());

    expect(await screen.findByText("失败段（以下是上游原话）")).toBeTruthy();
    expect(screen.getByText(upstream)).toBeTruthy();
    expect(screen.getByText("失败")).toBeTruthy();
  });

  it("keeps the server's own words when the download cannot start", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    actions.startMarketDataDownload.mockRejectedValue(
      new GatewayRequestError("交易对不在自选中：DOGEUSDT", { kind: "unknown", status: 400 }),
    );
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());

    expect(await screen.findByText("交易对不在自选中：DOGEUSDT")).toBeTruthy();
    expect(screen.queryByText("行情数据下载当前不可用。")).toBeNull();
  });

  it("adopts the running job on a 409 instead of reporting a failure", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
    actions.startMarketDataDownload.mockRejectedValue(
      new GatewayRequestError("已有下载任务在跑：dl_7。本次请求没有开始新的下载，可以用这个 id 查询它的进度。", {
        status: 409,
        kind: "unknown",
        detail: { job_id: "dl_7" },
      }),
    );
    actions.loadMarketDataDownload.mockResolvedValue(
      job("running", [entry({ status: "running", missing_bars: 120 })], "dl_7"),
    );
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());

    expect(await screen.findByText(/已有一个下载在跑/)).toBeTruthy();
    expect(actions.loadMarketDataDownload).toHaveBeenCalledWith("dl_7");
    expect(screen.getByText("下载中")).toBeTruthy();
    expect(screen.getByText(/dl_7 · 开始于/)).toBeTruthy();
    expect(screen.queryByText(/已有下载任务在跑/)).toBeNull();
  });

  it("adopts the download the gateway already reports as active when the panel opens", async () => {
    vi.useFakeTimers();
    try {
      actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);
      actions.loadActiveMarketDataDownload.mockResolvedValue(job("running", [entry({ missing_bars: 120 })], "dl_9"));
      actions.loadMarketDataDownload.mockResolvedValue(
        job("done", [entry({ status: "done", fetched_bars: 7 })], "dl_9"),
      );
      renderModal();
      await flush();
      await flush();

      expect(screen.getByText("下载中")).toBeTruthy();
      expect(screen.getByText(/dl_9 · 开始于/)).toBeTruthy();
      expect(actions.loadActiveMarketDataDownload).toHaveBeenCalledTimes(1);
      expect(screen.queryByText(/已有一个下载在跑/)).toBeNull();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(actions.loadMarketDataDownload).toHaveBeenCalledWith(
        "dl_9",
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      );
      expect(screen.getByText("已完成")).toBeTruthy();
      expect(screen.getByText("7 根")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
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
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(2);
  });

  it("says every key answered when none missed, and keeps the button usable again", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage()]);

    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "重探上游起点" }));

    expect(await screen.findByText("重探完成：2/2 个周期都问到了")).toBeTruthy();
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

describe("MarketDataModal storage", () => {
  it("shows total store usage and free disk space", async () => {
    actions.loadMarketStorage.mockResolvedValue(
      storageReport({
        total_bytes: 2.5 * 1024 ** 3,
        stores: [storeEntry({ bytes: 2.5 * 1024 ** 3 })],
      }),
    );

    renderModal();

    expect(await screen.findByText("行情库共 2.5 GB · 磁盘剩余 10.0 GB")).toBeTruthy();
    expect(screen.getByText("BTCUSDT")).toBeTruthy();
    expect(screen.getByText("2.5 GB")).toBeTruthy();
  });

  it("warns about low disk space without blocking the download", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([coverage({ symbol: "ETHUSDT" })]);
    actions.loadMarketStorage.mockResolvedValue(
      storageReport({ low_space: true, stores: [storeEntry({ symbol: "BTCUSDT" })] }),
    );

    renderModal();

    expect(await screen.findByText("磁盘剩余低于 2.0 GB")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    expect(startButton().disabled).toBe(false);
  });

  it("says free space is unreadable instead of pretending it is zero", async () => {
    actions.loadMarketStorage.mockResolvedValue(storageReport({ free_bytes: null, low_space: null }));

    renderModal();

    expect(await screen.findByText("行情库共 0 B · 磁盘剩余 无法读取")).toBeTruthy();
    expect(screen.queryByText(/磁盘剩余低于/)).toBeNull();
  });

  it("marks stores outside the watchlist as orphans", async () => {
    actions.loadMarketStorage.mockResolvedValue(
      storageReport({ stores: [storeEntry({ symbol: "DOGEUSDT", in_watchlist: false })] }),
    );

    renderModal();

    expect(await screen.findByText("DOGEUSDT")).toBeTruthy();
    expect(screen.getByText("不在自选")).toBeTruthy();
  });

  it("requires a second click before deleting a store and refreshes both readings", async () => {
    actions.loadMarketStorage
      .mockResolvedValueOnce(storageReport({ total_bytes: 1024 ** 3, stores: [storeEntry()] }))
      .mockResolvedValueOnce(storageReport());
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "删除" }));

    expect(screen.getByText(/删除 BTCUSDT 的行情库/)).toBeTruthy();
    expect(actions.deleteMarketStore).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
    await flush();
    await flush();

    expect(actions.deleteMarketStore).toHaveBeenCalledWith("BTCUSDT", expect.anything());
    expect(actions.loadMarketStorage).toHaveBeenCalledTimes(2);
    expect(actions.loadMarketDataCoverage).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("BTCUSDT")).toBeNull();
  });

  it("focuses cancel and keeps the outer modal open while the inline confirmation is active", async () => {
    actions.loadMarketStorage.mockResolvedValue(storageReport({ stores: [storeEntry()] }));
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "删除" }));

    const cancel = screen.getByRole("button", { name: "取消" });
    expect(document.activeElement).toBe(cancel);
    expect(screen.getAllByRole("button", { name: "关闭" }).every((button) => button.hasAttribute("disabled"))).toBe(
      true,
    );

    fireEvent.keyDown(cancel, { key: "Escape" });

    await waitFor(() => expect(screen.queryByRole("group")).toBeNull());
    expect(screen.getByRole("dialog", { name: "行情数据" })).toBeTruthy();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "删除" })));
  });

  it("keeps the confirmation open and shows the gateway's own words when deletion fails", async () => {
    actions.loadMarketStorage.mockResolvedValue(storageReport({ total_bytes: 1024 ** 3, stores: [storeEntry()] }));
    actions.deleteMarketStore.mockRejectedValue(
      new GatewayRequestError("行情库文件正被占用（可能有请求正在读取），稍后再试。", {
        kind: "unknown",
        status: 409,
      }),
    );
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    expect(await screen.findByText("删除失败")).toBeTruthy();
    expect(screen.getByText("行情库文件正被占用（可能有请求正在读取），稍后再试。")).toBeTruthy();
    expect(screen.getByRole("button", { name: "确认删除" })).toBeTruthy();
  });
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
    expect(screen.getByText((text) => text.includes("分析窗口 600 根，实得 370 根（已到上游最早）"))).toBeTruthy();
    const healthyRow = screen.getByText("账上完整").parentElement as HTMLElement;
    expect(healthyRow.textContent).toContain("1小时");
    expect(healthyRow.textContent).not.toContain("1周");
  });

  it("stays silent about the window when it is reachable or undetermined", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          coverageEntry({
            timeframe: "1h",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: WEEK_START_EPOCH,
            window_depth: windowDepth(),
          }),
          coverageEntry({ timeframe: "4h" }),
        ],
      }),
    ]);

    renderModal();
    await screen.findByText("BTCUSDT");

    expect(screen.queryByText((text) => text.includes("分析窗口"))).toBeNull();
    expect(screen.queryByText((text) => text.includes("够不上分析窗口"))).toBeNull();
    expect(screen.getByText("尚未下载")).toBeTruthy();
  });

  it("points at the older history upstream still has, without repeating it per row", async () => {
    actions.loadMarketDataCoverage.mockResolvedValue([
      coverage({
        timeframes: [
          coverageEntry({
            timeframe: "1h",
            covered_from: WEEK_START_EPOCH,
            covered_to: WEEK_END_EPOCH,
            missing_bars: 0,
            earliest_known_epoch: OLDER_UPSTREAM_EPOCH,
            window_depth: windowDepth(),
          }),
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
