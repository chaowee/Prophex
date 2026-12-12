import { describe, expect, it } from "vitest";

import { formatClockTime } from "@/ui/lib/presentation";
import {
  resolveChartFreshnessTimestamp,
  resolveChartStatusLabel,
  resolveMarketFreshness,
  resolveMarketFreshnessDisplay,
} from "./market-freshness";

describe("resolveMarketFreshness", () => {
  it("流连着但用户往回看了，那句不是「实时」", () => {
    // "connected" 说的是这条流，不是屏幕上这份。往回拖过 K 线还写"实时"，
    // 就是让一个读数替用户看不见的东西背书（§2 状态不撒谎）。
    expect(resolveMarketFreshness("connected", null, "live", false, false)).toBe("实时");
    expect(resolveMarketFreshness("connected", null, "live", true, false)).toBe("跟随已暂停 · 看的是历史");
  });

  it("流连着但一条推送都没收到时，不说「实时」", () => {
    // 手风琴刚打开、WebSocket 刚握手：连接是问到的事实，"这份是最新的"不是。
    expect(resolveMarketFreshness("connected", null, "live", false, true)).toBe("已连接 · 等待第一条推送");
    // 载荷自报 cached 时那一格已经说了"不是实时的"，不必再叠一句在等推送。
    expect(resolveMarketFreshness("connected", null, "cached", false, true)).toBe("最近快照");
  });

  it("载荷自报 cached 时，连接状态让位于「这份不是实时的」", () => {
    // cached 优先于 connected：流连着也可能拿的是快照，此时"实时"就是撒谎。
    expect(resolveMarketFreshness("connected", null, "cached", false, false)).toBe("最近快照");
    expect(resolveMarketFreshness("connected", "2026-09-17T09:00:00Z", "cached", true, false)).toBe(
      `最近快照 · 更新 ${formatClockTime(new Date("2026-09-17T09:00:00Z"))}`,
    );
  });

  it("钟点读数不跟浏览器 locale 切成 12 小时制", () => {
    // 中文界面里印出 "9:00:00 PM" 是同一行混两种书写系统。断言写成"时:分:秒、且没有 AM/PM"：
    // 在 12 小时制的 locale 下这条会红，在本机（zh-CN）改前改后都绿——所以它防的是环境，不是这次改动。
    const text = resolveMarketFreshness("disconnected", "2026-09-17T09:00:00Z", "live", false, false);
    expect(text).toMatch(/更新 \d{2}:\d{2}:\d{2}$/);
    expect(text).not.toMatch(/[AP]M/);
  });

  it("正在连接 / 正在重连念的是过程，不是一句结论", () => {
    expect(resolveMarketFreshness("connecting", null, "live", false, false)).toBe("正在连接");
    expect(resolveMarketFreshness("reconnecting", null, "live", false, true)).toBe("正在重连");
  });

  it("断开时：说了「没连上」就不再说成在等", () => {
    // 「等待行情」把一条**有结论**的事（问过了、没连上）说成了在等；且它与「正在连接」是两件事。
    expect(resolveMarketFreshness("disconnected", null, "live", false, false)).toBe("未连接到实时流");
    // 坏时间戳等于"没有可用时间戳"，不许把 NaN 拼进那句读数里。
    expect(resolveMarketFreshness("disconnected", "不是时间", "live", false, false)).toBe("未连接到实时流");
    expect(
      resolveMarketFreshness("disconnected", "2026-09-17T09:00:00Z", "live", false, false).startsWith(
        "REST 补洞 · 更新 ",
      ),
    ).toBe(true);
  });

  it("两种终态各自说各自的处置，不塌成一句「等待」", () => {
    // 鉴权失败是终态（token 不对，重连也不会好）；连接已满是暂时的拒绝（会自动重连）。
    expect(resolveMarketFreshness("auth_failed", null, "live", false, false)).toBe("行情鉴权失败 · 请检查本机 token");
    expect(resolveMarketFreshness("stream_full", null, "live", false, false)).toBe("实时流连接已满 · 会自动重连");
  });

  it("订阅被网关拒绝时也要说得出话（不是「REST 补洞」）", () => {
    // 网关不收这份订阅载荷（自选超限或字段不合法）：连接还好着，所以出路是就地重发一次订阅，
    // 而不是刷新页面——入口就是同排的「重新订阅」按钮，文案只说结论。
    expect(resolveMarketFreshness("rejected", null, "live", false, false)).toBe("订阅被网关拒绝");
  });

  it("帧在到、图却没前进时，那句不是「实时」", () => {
    expect(resolveMarketFreshness("connected", null, "live", false, false, 12)).toBe("已 12s 没有新数据进图");
    // 往回看历史时优先说"看的是历史"：那一句是用户自己的状态，比这里的异常更该先被看见。
    expect(resolveMarketFreshness("connected", null, "live", true, false, 12)).toBe("跟随已暂停 · 看的是历史");
  });

  it("徽章那颗念的是流的状态本身，不带读数那句话的口径", () => {
    expect(resolveChartStatusLabel("auth_failed")).toBe("行情鉴权失败");
    expect(resolveChartStatusLabel("stream_full")).toBe("实时流连接已满");
    expect(resolveChartStatusLabel("connected")).toBe("实时流");
  });

  it("顶栏常驻读数直接收敛阻断摘要与完整排障说明，不再依赖画布右下角长文", () => {
    const blocked = resolveMarketFreshnessDisplay("connected", "2026-09-17T09:00:00Z", "cached", false, false, null, {
      marketUnavailable: true,
      marketUnavailableDetail: "Binance region restricted (HTTP 451)",
    });
    expect(blocked.label).toBe("最近快照 · 出口地区受限 (HTTP 451)");
    expect(blocked.tooltip).toContain("HTTP 451");
    expect(blocked.tooltip).toContain("台湾或非受限欧洲节点");
    expect(blocked.popover?.guidance).toContain("美/加/英/荷/新/港/日");
    expect(blocked.popover?.guidance).toContain("台湾或非受限欧洲节点");
    expect(blocked.analysisHint).toContain("台湾或非受限欧洲节点");
    expect(blocked.attention).toBe(true);

    const attentionSnapshot = resolveMarketFreshnessDisplay("connected", null, "cached", false, false, null, {
      marketUnavailable: false,
      marketUnavailableDetail:
        "cached snapshot (last_success_at=2026-09-17T09:00:00+00:00; Binance access forbidden (HTTP 403))",
    });
    expect(attentionSnapshot.label).toBe("最近快照 · 节点访问受限 (HTTP 403)");
    expect(attentionSnapshot.tooltip).toContain("HTTP 403");

    const droppedAfterLive = resolveMarketFreshnessDisplay("connected", null, "live", false, false, null, {
      marketUnavailable: true,
      marketUnavailableDetail: "行情探测请求超时",
    });
    expect(droppedAfterLive.label).toBe("行情源不可用 · 探测超时");
    expect(droppedAfterLive.attention).toBe(true);

    const symbolOnly = resolveMarketFreshnessDisplay("connected", null, "live", false, false, null, {
      marketUnavailable: false,
      symbolUnavailable: true,
    });
    expect(symbolOnly.label).toBe("当前交易对实时行情暂不可用");
    expect(symbolOnly.attention).toBe(true);
  });

  it("结合网关实测代理出口对未开代理、死端口与节点超时做四象限定性", () => {
    const directTimeout = resolveMarketFreshnessDisplay(
      "disconnected",
      "2026-09-17T09:00:00Z",
      "cached",
      false,
      false,
      null,
      {
        marketUnavailable: true,
        marketUnavailableDetail: "Binance live probe request_timeout",
        marketEgress: { mode: "direct", proxy_url: null },
      },
    );
    expect(directTimeout.label).toBe("最近快照 · 未开系统代理");
    expect(directTimeout.popover?.egressLabel).toBe("直连（未检测到系统代理）");
    expect(directTimeout.popover?.guidance).toContain("HTTP / 混合端口");
    expect(directTimeout.analysisHint).toBe("未检测到系统代理，开启系统代理并重试后即可启动分析");

    const deadLocalProxy = resolveMarketFreshnessDisplay("disconnected", null, "cached", false, false, null, {
      marketUnavailable: true,
      marketUnavailableDetail: "Binance live probe proxy_error",
      marketEgress: { mode: "proxy", proxy_url: "http://127.0.0.1:7890" },
    });
    expect(deadLocalProxy.label).toBe("最近快照 · 本地代理未响应");
    expect(deadLocalProxy.popover?.egressLabel).toBe("系统代理 http://127.0.0.1:7890");
    expect(deadLocalProxy.popover?.headline).toContain("127.0.0.1:7890");
    expect(deadLocalProxy.analysisHint).toBe("本机系统代理未响应，检查代理软件运行状态并重试后即可启动分析");

    const deadProxyNode = resolveMarketFreshnessDisplay("disconnected", null, "cached", false, false, null, {
      marketUnavailable: false,
      marketUnavailableDetail:
        "cached snapshot (last_success_at=2026-09-17T09:00:00+00:00; Binance live probe request_timeout)",
      marketEgress: { mode: "proxy", proxy_url: "http://127.0.0.1:7890" },
    });
    expect(deadProxyNode.label).toBe("最近快照 · 代理节点超时");
    expect(deadProxyNode.popover?.egressLabel).toBe("系统代理 http://127.0.0.1:7890");
    expect(deadProxyNode.popover?.guidance).toContain("节点");
    expect(deadProxyNode.analysisHint).toBe("当前代理节点连接超时，切换代理节点并重试后即可启动分析");
  });

  it("cached 快照忽略本机读库的挂钟 refreshed_at，仅采用真实存在过的 snapshot_at", () => {
    const coldOfflineTs = resolveChartFreshnessTimestamp(
      { data_source: "cached", snapshot_at: null, refreshed_at: "2026-09-17T09:05:00Z" },
      { snapshot_at: null, refreshed_at: "2026-09-17T09:05:00Z" },
    );
    expect(coldOfflineTs).toBeNull();
    expect(resolveMarketFreshness("disconnected", coldOfflineTs, "cached", false, false)).toBe("最近快照");

    const postLiveTs = resolveChartFreshnessTimestamp(
      { data_source: "cached", snapshot_at: null, refreshed_at: "2026-09-17T09:10:00Z" },
      { snapshot_at: "2026-09-17T09:00:00Z", refreshed_at: "2026-09-17T09:10:00Z" },
    );
    expect(postLiveTs).toBe("2026-09-17T09:00:00Z");
  });
});
