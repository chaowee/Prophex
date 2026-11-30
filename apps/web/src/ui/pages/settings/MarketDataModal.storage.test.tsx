import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// 只替换请求函数：常量与类型保持真身（与 MarketDataModal.test 同一套装置）。
vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./market-data-modal-test-harness")).marketDataModalActions,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import { MarketDataModal } from "./MarketDataModal";
import {
  coverage,
  flush,
  marketDataModalActions as actions,
  startButton,
  storageReport,
  storeEntry,
  stubMarketDataModalActions,
} from "./market-data-modal-test-harness";

function renderModal() {
  return render(<MarketDataModal open onOpenChange={vi.fn()} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  stubMarketDataModalActions();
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
    // 仅警告：选定深度之后下载仍可开始。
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
    // 存储读数重读了一次（打开 + 删除后），覆盖读数也跟着重读。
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
    // 那一次请求没落地：确认态不能消失。
    expect(screen.getByRole("button", { name: "确认删除" })).toBeTruthy();
  });
});
