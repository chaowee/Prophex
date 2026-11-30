import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const settingsMock = vi.hoisted(() => ({ loadSettings: vi.fn() }));
const networkMock = vi.hoisted(() => ({ reconnectUpstreams: vi.fn() }));

vi.mock("@/ui/pages/settings/settings-client", () => ({
  loadSettings: settingsMock.loadSettings,
}));

vi.mock("@/ui/lib/network-client", () => ({
  reconnectUpstreams: networkMock.reconnectUpstreams,
}));

import type { DiagnosticsSummaryResponse } from "@/ui/pages/settings/settings-client";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

import { UNKNOWN_PROVIDER_RUNTIME_LABEL } from "./app-utils";
import { markUiPreferencesDegraded } from "@/ui/lib/ui-preferences-store";
import { useGatewayStatusController } from "./use-gateway-status-controller";

function diagnostics(status: "ok" | "attention" | "fail"): DiagnosticsSummaryResponse {
  return {
    overall_status: status,
    updated_at: null,
    checks: [
      { check_id: "market_live", status, label: "行情连接", detail: "detail" },
      { check_id: "deepseek_model", status, label: "DeepSeek", detail: "detail" },
    ],
  } as unknown as DiagnosticsSummaryResponse;
}

const watchlist = [{ symbol: "BTCUSDT" }] as unknown as MarketSymbolsResponseItem[];
const fulfilled = <T,>(value: T) => ({ status: "fulfilled" as const, value });
const rejected = { status: "rejected" as const, reason: new Error("gateway unreachable") };

/** 选项对象必须只建一次：每次渲染都造新的回调会让 syncGatewayState 换身份、重复水合。 */
function renderController(requestGatewaySync: unknown) {
  const options = {
    requestGatewaySync: requestGatewaySync as never,
    applyWatchlistItems: vi.fn(),
    clearFeedback: vi.fn(),
  };
  return renderHook(() => useGatewayStatusController(options));
}

/** 第一轮诊断明确报 fail，之后的轮次诊断请求失败（自选列表仍成功）。 */
function requestWithFailingDiagnostics() {
  return vi
    .fn()
    .mockResolvedValueOnce({
      watchlistResult: fulfilled(watchlist),
      diagnosticsResult: fulfilled(diagnostics("fail")),
    })
    .mockResolvedValue({ watchlistResult: fulfilled(watchlist), diagnosticsResult: rejected });
}

describe("useGatewayStatusController", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    settingsMock.loadSettings.mockResolvedValue({ system: { gateway_sync_interval_seconds: 30 } });
    networkMock.reconnectUpstreams.mockResolvedValue(null);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("stops claiming an outage when a later round has no diagnostics answer", async () => {
    const { result } = renderController(requestWithFailingDiagnostics());

    await waitFor(() => expect(result.current.marketUnavailable).toBe(true));
    expect(result.current.marketLiveStatus).toBe("fail");

    await act(async () => {
      await result.current.handleRetryGatewayConnection();
    });

    expect(networkMock.reconnectUpstreams).toHaveBeenCalledTimes(1);

    // 回归护栏：此前只在诊断 fulfilled 时写入，于是 true 会一直被保留（自选请求成功时
    // 那条分支还会提前 return），表现为"左栏有实时价格、主区域却一直挂着行情不可用"。
    expect(result.current.marketUnavailable).toBeNull();
    // 完整状态与布尔一起回到未知：中栏的连接门不能沿用上一轮的 fail/ok。
    expect(result.current.marketLiveStatus).toBeNull();
    // 结论与原文一起清空：只清布尔会把上一轮的原因留在离线卡上。
    expect(result.current.marketUnavailableDetail).toBeNull();
  });

  it("keeps the full market_live status so the canvas gate can tell cached from live", async () => {
    const { result } = renderController(
      vi.fn().mockResolvedValue({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics("attention")),
      }),
    );

    await waitFor(() => expect(result.current.marketLiveStatus).toBe("attention"));
    // attention 不是 outage：布尔仍是"未失败"，告警也不亮；中栏的门另读完整状态，顶栏读数可读出快照成因。
    expect(result.current.marketUnavailable).toBe(false);
    expect(result.current.marketUnavailableDetail).toBe("detail");
    expect(result.current.runtimeAlert).toBeNull();
  });

  it("reports market_live=ok as the only status that opens the gate", async () => {
    const { result } = renderController(
      vi.fn().mockResolvedValue({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics("ok")),
      }),
    );

    await waitFor(() => expect(result.current.marketLiveStatus).toBe("ok"));
    expect(result.current.marketUnavailable).toBe(false);
  });

  it("takes the model label back to unknown when a later round has no diagnostics answer", async () => {
    // 同一条路径上行情那一格回到了未知，模型标签却留着上一轮的结论——
    // 诊断连着失败期间侧栏可以一直挂着「DeepSeek 可用」，而没有任何一次探测还支持它。
    const { result } = renderController(requestWithFailingDiagnostics());

    await waitFor(() => expect(result.current.marketUnavailable).toBe(true));
    expect(result.current.providerRuntimeLabel).not.toBe(UNKNOWN_PROVIDER_RUNTIME_LABEL);

    await act(async () => {
      await result.current.handleRetryGatewayConnection();
    });

    expect(result.current.providerRuntimeLabel).toBe(UNKNOWN_PROVIDER_RUNTIME_LABEL);
  });

  it("carries the market_live detail so the offline card can name the cause", async () => {
    const { result } = renderController(
      vi.fn().mockResolvedValue({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics("fail")),
      }),
    );

    await waitFor(() => expect(result.current.marketUnavailable).toBe(true));
    expect(result.current.marketUnavailableDetail).toBe("detail");
  });

  it("does not carry a cause when the market source is fine", async () => {
    const { result } = renderController(
      vi.fn().mockResolvedValue({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics("ok")),
      }),
    );

    await waitFor(() => expect(result.current.marketUnavailable).toBe(false));
    // 该交易对请求失败那一档与 market_live 无关；挂着原文会让卡片说一句无关的话。
    expect(result.current.marketUnavailableDetail).toBeNull();
  });

  it("clears a latched outage on the next heartbeat too", async () => {
    vi.useFakeTimers();
    const { result } = renderController(requestWithFailingDiagnostics());

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.marketUnavailable).toBe(true);

    // 心跳走的是非强制路径，同样拿不到诊断结论
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });

    expect(result.current.marketUnavailable).toBeNull();
  });

  it("announces the model check transition once per change, not every heartbeat", async () => {
    // 模型清单的消费者靠这条跃迁事件重读 /settings：首见与**变化**各喊一次，
    // 同态的心跳轮不重复喊——不然清单消费方每个心跳都要白打一次设置读取。
    vi.useFakeTimers();
    let round = 0;
    const requestGatewaySync = vi.fn().mockImplementation(async () => {
      round += 1;
      const status = round >= 3 ? "fail" : "ok";
      return {
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics(status)),
      };
    });
    const dispatchSpy = vi.spyOn(window, "dispatchEvent");
    renderController(requestGatewaySync);

    const announcedCount = () =>
      dispatchSpy.mock.calls.filter(([event]) => (event as Event).type === "prophex:model-status-updated").length;

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    // 首次拿到结论也是一次跃迁（从无到有）。
    expect(announcedCount()).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(announcedCount()).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    // 状态跃迁（connected→failed）要喊。
    expect(announcedCount()).toBe(2);
  });

  it("re-reads preferences on heartbeats while the last load was degraded", async () => {
    // degraded（本轮偏好读失败）期间心跳也带着 refreshPreferences：读到服务器真值之前
    // 一切偏好写都留在内存（防兜底值反写覆盖服务器），重试是唯一出路——
    // 不是等用户点「重试连接」。
    markUiPreferencesDegraded();
    vi.useFakeTimers();
    const requestGatewaySync = vi.fn().mockResolvedValue({
      watchlistResult: fulfilled(watchlist),
      diagnosticsResult: fulfilled(diagnostics("ok")),
    });
    renderController(requestGatewaySync);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(requestGatewaySync.mock.calls[0]?.[0]).toMatchObject({ refreshPreferences: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(requestGatewaySync.mock.calls[1]?.[0]).toMatchObject({ refreshPreferences: true });
  });

  it("tells an auth rejection apart from an unreachable gateway", async () => {
    // 401/403 是"网关活着但不接受这个请求"（本地 token 不匹配），与够不着是两件事：
    // 混成一句"网关离线"会把排查方向带到网络上（这次就是这么被带偏的）。
    const authError = Object.assign(new Error("invalid_local_token"), { kind: "auth" });
    const requestGatewaySync = vi.fn().mockResolvedValue({
      watchlistResult: { status: "rejected" as const, reason: authError },
      diagnosticsResult: { status: "rejected" as const, reason: authError },
    });

    const { result } = renderController(requestGatewaySync);

    await waitFor(() => expect(result.current.gatewayConnected).toBe(false));
    expect(result.current.gatewayFailureReason).toBe("auth");
  });

  it("does not try to rebuild upstream connections when the token is rejected", async () => {
    const authError = Object.assign(new Error("invalid_local_token"), { kind: "auth" });
    const requestGatewaySync = vi.fn().mockResolvedValue({
      watchlistResult: { status: "rejected" as const, reason: authError },
      diagnosticsResult: { status: "rejected" as const, reason: authError },
    });

    const { result } = renderController(requestGatewaySync);
    await waitFor(() => expect(result.current.gatewayFailureReason).toBe("auth"));

    await act(async () => {
      await result.current.handleRetryGatewayConnection();
    });

    // 鉴权失败与代理无关：重连只会白等，必须只走诊断。
    expect(networkMock.reconnectUpstreams).not.toHaveBeenCalled();
  });

  it("marks the gateway offline when a heartbeat round loses both requests", async () => {
    vi.useFakeTimers();
    const requestGatewaySync = vi
      .fn()
      // 第一轮：一切正常 ⇒ 网关已连接
      .mockResolvedValueOnce({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled(diagnostics("ok")),
      })
      // 之后：两个请求都失败（网关已断）
      .mockResolvedValue({ watchlistResult: rejected, diagnosticsResult: rejected });

    const { result } = renderController(requestGatewaySync);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.gatewayConnected).toBe(true);
    expect(result.current.providerRuntimeLabel).toBe("DeepSeek 可用");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });

    // 回归护栏：非强制路径此前直接 return，把上一次的 true 一直留着——侧栏显示
    // "网关已连接"而网关其实已经断了。同时清掉模型结论（不可达时无从得知）。
    expect(result.current.gatewayConnected).toBe(false);
    expect(result.current.gatewayFailureReason).toBe("unreachable");
    expect(result.current.providerRuntimeLabel).toBe("模型状态未知");
    expect(result.current.marketUnavailable).toBeNull();
  });

  it("marks the gateway connected as soon as the watchlist request succeeds", async () => {
    const requestGatewaySync = vi.fn((options: { onWatchlist?: (items: MarketSymbolsResponseItem[]) => void }) => {
      options.onWatchlist?.(watchlist);
      // 诊断这一路永不返回：连接结论应当来自已经成功的自选请求，而不是等它。
      return new Promise(() => undefined);
    });

    const { result } = renderController(requestGatewaySync);

    await waitFor(() => expect(result.current.gatewayConnected).toBe(true));
    expect(result.current.providerRuntimeLabel).toBe("模型检测中");
  });

  it("synchronizes and clears marketEgress alongside the diagnostics round", async () => {
    const requestGatewaySync = vi
      .fn()
      .mockResolvedValueOnce({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: fulfilled({
          ...diagnostics("fail"),
          market_egress: { mode: "proxy", proxy_url: "http://127.0.0.1:7890" },
        }),
      })
      .mockResolvedValue({
        watchlistResult: fulfilled(watchlist),
        diagnosticsResult: rejected,
      });

    const { result } = renderController(requestGatewaySync);

    await waitFor(() =>
      expect(result.current.marketEgress).toEqual({ mode: "proxy", proxy_url: "http://127.0.0.1:7890" }),
    );

    await act(async () => {
      await result.current.handleRetryGatewayConnection();
    });

    expect(result.current.marketEgress).toBeNull();
  });
});
