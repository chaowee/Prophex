import { act, fireEvent, render, screen, within } from "@testing-library/react";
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
    // 问不到 ≠ 没有在跑：以前这一格整块不渲染，面板看上去就是"没有下载在跑"，
    // 而「开始下载」还是可点的——用户会以为什么都没发生。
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

    // 摘要把占用与事实合进同一段——用包含匹配，不让断言绑死排版。
    expect(screen.getByText((text) => text.includes("还没有库文件"))).toBeTruthy();
    expect(screen.queryByText((text) => /^库文件 0 B$/.test(text))).toBeNull();
    expect(screen.getByText((text) => text.includes("库文件 5.0 MB"))).toBeTruthy();
    // 摘要行：未知单列计数，缺口给根数合计；健康聚合为「账上完整」。
    expect(screen.getByText((text) => text.includes("1 个周期尚未下载"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("1 个周期无法判定"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("2/3 有缺口"))).toBeTruthy();
    expect(screen.getByText((text) => text.includes("共 50 根"))).toBeTruthy();
    // 明细（收起时也在文档里）：未知与缺口逐行照旧三态互斥；「缺 0 根」不再逐行出现，
    // 健康周期聚合成一行「账上完整」。
    expect(screen.getByText("尚未下载")).toBeTruthy();
    expect(screen.getByText((text) => text.includes("缺口无法判定"))).toBeTruthy();
    expect(screen.queryByText(/缺 0 根/)).toBeNull();
    expect(screen.getByText((text) => text.includes("账上完整"))).toBeTruthy();
    // 上游起点：库起点正好是上游起点的那行说「已到上游最早」；
    // 没探测过的周期不再逐行重复，只在「上游起点」那一行汇总一次。
    expect(screen.getAllByText((text) => text.includes("已到上游最早")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\d+ 个周期尚未确认上游起点/).length).toBeGreaterThan(0);
    // 日期去秒：明细里不许再出现 时:分:秒 的整串时间戳。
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

    // 全完整 → 摘要说「账上完整」，且 BTCUSDT 卡里没有「有缺口」这类与事实相反的句子。
    expect(screen.getByText((text) => text.includes("2/2 账上完整"))).toBeTruthy();
    const btcCard = screen.getByText("BTCUSDT").closest("details") as HTMLDetailsElement;
    expect(btcCard.textContent?.includes("有缺口")).toBe(false);
    // 明细排序：未知（尚未下载 → 无法判定）在最前，缺口按根数降序；
    // SOLUSDT 没有健康周期 → 没有聚合行。
    const solCard = screen.getByText("SOLUSDT").closest("details") as HTMLDetailsElement;
    const labels = [...solCard.querySelectorAll(".settings-coverage-card__detail strong")]
      .map((node) => node.textContent)
      // 动作行不参与"未知在前、缺口降序"这个排序判据。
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

    // 下载按交易对全周期：周期不需要用户再选一遍，请求里带的是覆盖表里的那两组。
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

    // 右端控件与标题同行的语言（「下载进度」那一行就是这样）：按钮跟标题在一个容器里，
    // 不再漂在那段说明文字旁边。
    const headingRow = screen.getByRole("heading", { name: "下载深度" }).parentElement as HTMLElement;
    expect(within(headingRow).getByRole("button", { name: "开始下载" })).toBeTruthy();
    expect(within(headingRow).queryByText(/将对上列/)).toBeNull();
    // 那句话本身照旧：文字与样式都没动，只是回到了普通段落的位置。
    expect(screen.getByText("将对上列 1 个交易对 × 2 个周期（共 2 段）下载所选深度。")).toBeTruthy();
  });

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
    // 取消是请求：网关这一刻还在跑，返回的仍是 running（按页检查，所以这一批取完才停）。
    actions.cancelMarketDataDownload.mockResolvedValue(job("running", [entry()]));
    renderModal();
    await screen.findByText("BTCUSDT");

    fireEvent.click(screen.getByRole("radio", { name: "1 年" }));
    fireEvent.click(startButton());
    expect(await screen.findByText("下载中")).toBeTruthy();
    // 还没点取消：还没有可解释的事发生，这一行不该在场。
    expect(screen.queryByText(/取消已请求/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "取消下载" }));
    expect(actions.cancelMarketDataDownload).toHaveBeenCalledWith("dl_1");
    // 请求回来了、任务还在 running（`cancelling` 此时已经是 false），这句话仍然必须在场。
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

      // 网关收工了：这句话的在场时间结束，由"任务已结束"接手。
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

      expect(actions.loadMarketDataDownload).toHaveBeenCalledWith("dl_1");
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

    // 接管：轮询切到网关点名的那一个任务，进度照常显示。
    expect(await screen.findByText(/已有一个下载在跑/)).toBeTruthy();
    expect(actions.loadMarketDataDownload).toHaveBeenCalledWith("dl_7");
    expect(screen.getByText("下载中")).toBeTruthy();
    expect(screen.getByText(/dl_7 · 开始于/)).toBeTruthy();
    // 有任务在跑就不该说"失败"：网关那句话一个字都不该出现在界面上。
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

      // 面板重新打开时在跑的那一个还在屏幕上：任务行、状态、进度都回来了。
      expect(screen.getByText("下载中")).toBeTruthy();
      expect(screen.getByText(/dl_9 · 开始于/)).toBeTruthy();
      expect(actions.loadActiveMarketDataDownload).toHaveBeenCalledTimes(1);
      // 这是"自己发现的"，不是"接管"：409 那句"本次没有开始新的下载"说的是点了「开始下载」的路径。
      expect(screen.queryByText(/已有一个下载在跑/)).toBeNull();

      // 轮询也接上了：2s 后取到的是**这个**任务的终态，而不是一个没人管的快照。
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(actions.loadMarketDataDownload).toHaveBeenCalledWith("dl_9");
      expect(screen.getByText("已完成")).toBeTruthy();
      expect(screen.getByText("7 根")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("asks again on every open, so「这次没读到」still means 这次", async () => {
    // 只在挂载时问一次的话：失败之后那一格会在这页一直开着的时间里反复指着一件早就过去的事。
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

    // 「不设默认、每次选」：重开时没有任何预设被选中，开始下载仍然不可用。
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
});
