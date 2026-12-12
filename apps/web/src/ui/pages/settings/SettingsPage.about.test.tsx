import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import {
  clientActions as actions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

import { SettingsPage } from "./SettingsPage";
import { makeSettings } from "./settings-response-test-helper";

describe("SettingsPage · 关于", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("shows the current version expanded and older versions behind a collapsed history toggle", async () => {
    stubDiagnosticsActions();
    const { container } = render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "关于" });
    expect(screen.getByText(/本地优先、开源的 AI 交易分析工作台/)).toBeTruthy();

    await waitFor(() => expect(actions.loadMigrations).toHaveBeenCalled());
    const versionRow = screen.getByText("当前版本").closest(".settings-action-row");
    expect(within(versionRow as HTMLElement).getByText("0.4.0")).toBeTruthy();

    expect(screen.getByText("版本迭代说明")).toBeTruthy();
    expect(screen.getByText("v0.4.0")).toBeTruthy();
    expect(screen.getByText("v0.3.0")).toBeTruthy();
    expect(screen.getByText("v0.2.0")).toBeTruthy();
    expect(screen.getByText("v0.1.0")).toBeTruthy();
    expect(screen.getAllByText("新增功能").length).toBeGreaterThan(0);
    expect(screen.getByText(/多空论证管线/)).toBeTruthy();

    // 各版本都没有可查证的发布日期：时间轴只渲染版本 pill，不编日期。
    expect(container.querySelector(".settings-release-notes__date")).toBeNull();

    // 当前版本展开，旧版本默认收起：新增版本不会把下方赞助区一路推走。
    const history = container.querySelector<HTMLDetailsElement>(".settings-release-notes__history");
    expect(history?.open).toBe(false);
    expect(within(history as HTMLElement).getByText("v0.3.0")).toBeTruthy();
    fireEvent.click(within(history as HTMLElement).getByText("历史版本（3）"));
    expect(history?.open).toBe(true);

    // 只读页不放保存/全局重置：它们在这里没有对象，重置还会顺手覆盖别处的设置。
    expect(screen.queryByRole("button", { name: "保存更改" })).toBeNull();
    expect(screen.queryByRole("button", { name: "保存设置" })).toBeNull();
    expect(screen.queryByRole("button", { name: "恢复全部默认" })).toBeNull();
  });

  it("renders the three sponsor channels with the verified BEP20 address", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    expect(screen.getByText("你的赞助，会让下一次迭代来得更快。")).toBeTruthy();
    expect(screen.getByText("赞助不影响任何功能，Apache-2.0 许可照旧。")).toBeTruthy();
    expect(screen.getByText("币安 Pay")).toBeTruthy();
    expect(screen.getByText("链上转账：USDT / ETH / BNB / BTC")).toBeTruthy();
    expect(screen.getByText("仅限 BNB Smart Chain (BEP20) 网络，转错网络无法退回。")).toBeTruthy();
    expect(screen.getByText("微信")).toBeTruthy();
    // 地址全文可读：逐位核对是这一格的承诺，所以不截断、不缩写。
    expect(screen.getByText("0x7551820e12420da0ead8b9eb5d1aa6b777f4e721")).toBeTruthy();
  });

  it("copies the on-chain address and says so", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "复制地址" }));

    expect(writeText).toHaveBeenCalledWith("0x7551820e12420da0ead8b9eb5d1aa6b777f4e721");
    await waitFor(() => expect(screen.getByText("已复制")).toBeTruthy());
  });

  it("says the copy failed instead of pretending it worked", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "复制地址" }));

    await waitFor(() => expect(screen.getByText("复制失败")).toBeTruthy());
  });

  it("opens the QR in a lightbox from its card", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "币安 Pay 收款码" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "币安 Pay" })).toBeTruthy();
  });

  it("says the version could not be read instead of inventing one", async () => {
    stubDiagnosticsActions();
    actions.loadMigrations.mockRejectedValueOnce(new Error("offline"));
    const { container } = render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "关于" });

    expect(await screen.findByText(/这次没读到版本/)).toBeTruthy();
    const versionRow = screen.getByText("当前版本").closest(".settings-action-row");
    expect(within(versionRow as HTMLElement).queryByText("0.1.0")).toBeNull();
    // 静态更新摘要仍然可读；未知版本只是不标"当前"。
    expect(screen.getByText("v0.1.0")).toBeTruthy();
    expect(container.querySelector(".settings-release-notes__current")).toBeNull();
  });
});
