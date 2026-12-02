import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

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

// `renderModal` 住在本文件（装置刻意不 import 组件，避免与 `vi.mock` 工厂形成循环依赖）。
function renderModal() {
  return render(<MarketDataModal open onOpenChange={vi.fn()} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  stubMarketDataModalActions();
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
      expect(actions.loadMarketDataDownload).toHaveBeenCalledWith("dl_9");
      expect(screen.getByText("已完成")).toBeTruthy();
      expect(screen.getByText("7 根")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
});
