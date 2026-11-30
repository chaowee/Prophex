import { describe, expect, it } from "vitest";

import { resolveMarketSourceState } from "./market-source-state";

// 输入形状从公开函数反推：接口本身不再从导出面伸出，测试与实现保持同形。
type MarketSourceInputs = Parameters<typeof resolveMarketSourceState>[0];

/** 网关与行情源都正常：各用例只覆盖自己关心的那几格。 */
const HEALTHY: MarketSourceInputs = { gatewayDown: null, marketUnavailable: false };

function state(inputs: Partial<MarketSourceInputs>) {
  return resolveMarketSourceState({ ...HEALTHY, ...inputs });
}

/** 取"有结论"那一支的卡片：`card` 是等待卡与故障卡的联合，字段级断言要先把类型收窄。 */
function downCard(inputs: Partial<MarketSourceInputs>) {
  const result = state(inputs);
  if (result.kind !== "down") throw new Error(`期望 down，实得 ${result.kind}`);
  return result.card;
}

describe("resolveMarketSourceState", () => {
  it("concludes nothing before the first diagnostics round", () => {
    // 首帧永远是这一格：`null` 是"本轮没有结论"，把它读成"在线"或"不可用"都是替还没查的事下结论。
    const first = state({ marketUnavailable: null });

    expect(first.kind).toBe("unknown");
    expect(first.card).toEqual({
      title: "正在确认行情源",
      detail: null,
      canRetry: false,
    });
  });

  it("names the gateway when it is unreachable", () => {
    expect(state({ gatewayDown: "unreachable" })).toMatchObject({
      kind: "down",
      cause: "gateway",
      card: { detail: "网关暂不可达。请检查网关是否在运行后重试。", cause: null, canRetry: true },
    });
  });

  it("tells「问过了、没答上来」apart from「还没问」", () => {
    // 两者都拿不到结论，但一个是"本来就在等"（不给重试），另一个必须**说出路**——
    // 诊断请求持续失败时，把失败说成"正在确认"就是让用户一直等一件不会自己好的事。
    const unconfirmed = state({ marketUnavailable: null, diagnosticsFailed: true });
    expect(unconfirmed.kind).toBe("unconfirmed");
    expect(unconfirmed.card).toEqual({
      title: "没能确认行情源",
      detail: "连通诊断这一轮没拿到结论。行情可能可用，也可能不可用。",
      canRetry: true,
    });
    // 答上来之后（哪怕结论是"不可用"）就不再是"没答上来"。
    expect(state({ marketUnavailable: null, diagnosticsFailed: false }).kind).toBe("unknown");
    expect(state({ marketUnavailable: true, diagnosticsFailed: true }).kind).toBe("down");
  });

  it("names the token when the gateway rejects it, and that wins over the market check", () => {
    // 401 与"够不着"处置方向相反：一个是重启 Prophex 注入 token，一个是查网关/网络。
    // 两者同时成立时按 token 说——网关是活的，这一条更接近真相。
    const down = state({ gatewayDown: "auth", marketUnavailable: true, marketUnavailableDetail: "行情探测请求超时" });

    expect(down).toMatchObject({ kind: "down", cause: "auth", card: { cause: null } });
    expect(down.card?.detail).toContain("本地 token 不被网关接受");
    expect(down.card?.detail).toContain("重新启动 Prophex");
  });

  it("carries the diagnostics detail when the source itself failed", () => {
    const down = state({ marketUnavailable: true, marketUnavailableDetail: "行情探测请求超时" });

    expect(down).toMatchObject({
      kind: "down",
      cause: "market",
      detail: "行情探测请求超时",
      card: {
        title: "实时行情暂不可用",
        detail: "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
        cause: "行情探测请求超时",
        // 只有这一档带可能性：够不到 Binance 时最常见的原因就是本机出不去。
        hint: "网络或代理（VPN/CLASH）不通时常见",
        canRetry: true,
      },
    });
  });

  it("blames this symbol only when nothing else has concluded", () => {
    // 该交易对失败不会让别的出口也跟着变：它的成因是唯一由画布那一层传进来的。
    expect(state({ symbolError: "当前交易对实时行情暂不可用。" })).toMatchObject({
      kind: "down",
      cause: "symbol",
      card: { detail: "当前交易对的行情暂不可用。请重试连接。", cause: null },
    });
  });

  it("keeps a wider conclusion ahead of the symbol-level one", () => {
    // 否则"未开代理"会被说成"这个交易对的问题"——同一批输入下，越靠外的结论越接近真相。
    const down = state({ marketUnavailable: true, symbolError: "当前交易对实时行情暂不可用。" });

    expect(down.kind).toBe("down");
    expect(down.card?.detail).toBe("实时行情暂不可用。请检查网关与 Binance 连接后重试。");
  });

  it("reports ok when both sides are fine", () => {
    const ok = state({});
    const live = state({ marketLiveStatus: "ok" });

    expect(ok.kind).toBe("ok");
    expect(live.kind).toBe("ok");
    // ok 没有卡片：那一格说什么由各出口自己定（空列表 / 工作台 / 常驻读数）。
    expect(ok.card).toBeNull();
  });

  it("treats a cached market as degraded, not as ok or an outage", () => {
    // attention = live 源本轮不可用、只剩本地快照：它不是 outage（不进告警），但中栏的严格
    // live 门要据此关掉缓存图，所以它必须有自己的一档。
    const degraded = state({ marketLiveStatus: "attention" });

    expect(degraded.kind).toBe("degraded");
    expect(degraded.card).toEqual({
      title: "实时行情暂不可用",
      detail: "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
      cause: null,
      hint: null,
      canRetry: true,
    });
  });

  it("keeps the global cached conclusion ahead of a symbol-level failure", () => {
    // 只剩快照是全局结论；单标的失败不该把它说成"这个交易对的问题"。
    const degraded = state({
      marketLiveStatus: "attention",
      symbolError: "当前交易对实时行情暂不可用。",
    });

    expect(degraded.kind).toBe("degraded");
  });

  it("lets a real market failure win over the cached conclusion", () => {
    const down = state({ marketUnavailable: true, marketLiveStatus: "fail" });

    expect(down.kind).toBe("down");
    expect(down.card?.detail).toBe("实时行情暂不可用。请检查网关与 Binance 连接后重试。");
  });

  it("keeps the four pieces of advice distinct", () => {
    // 四档成因的句子互不相同：抄错一行会把两种不同的病说成同一句，而每一档的处置办法都不一样。
    // 经公开 API 取四档卡片（auth > gateway > market > symbol 各自的触发输入）。
    const advices = [
      downCard({ gatewayDown: "auth" }).detail,
      downCard({ gatewayDown: "unreachable" }).detail,
      downCard({ marketUnavailable: true }).detail,
      downCard({ symbolError: "boom" }).detail,
    ];

    expect(new Set(advices).size).toBe(advices.length);
    expect(advices).toHaveLength(4);
  });

  it("gives a possibility hint only to the market cause", () => {
    // 可能性是"常见原因"，只有够不到 Binance 那一档有资格说：另外三档的处置建议已经点明了查什么，
    // 在那儿再猜一句会把排查方向带偏（尤其 auth —— 那是前端 token 的事，与网络无关）。
    const hints = {
      gateway: downCard({ gatewayDown: "unreachable" }).hint,
      auth: downCard({ gatewayDown: "auth" }).hint,
      market: downCard({ marketUnavailable: true, marketUnavailableDetail: "行情探测请求超时" }).hint,
      symbol: downCard({ symbolError: "当前交易对实时行情暂不可用。" }).hint,
    };

    expect(hints).toEqual({
      gateway: null,
      auth: null,
      market: "网络或代理（VPN/CLASH）不通时常见",
      symbol: null,
    });
  });

  it("omits the unreachable-proxy hint when Binance already responded with a region or rate block", () => {
    expect(downCard({ marketUnavailable: true, marketUnavailableDetail: "http_451" }).hint).toBeNull();
    expect(
      downCard({ marketUnavailable: true, marketUnavailableDetail: "Binance region restricted (HTTP 451)" }).hint,
    ).toBeNull();
    expect(downCard({ marketUnavailable: true, marketUnavailableDetail: "http_429" }).hint).toBeNull();
  });

  it("refines the offline hint when the gateway reports direct or proxied egress", () => {
    expect(
      downCard({
        marketUnavailable: true,
        marketUnavailableDetail: "行情探测请求超时",
        marketEgress: { mode: "direct", proxy_url: null },
      }).hint,
    ).toBe("当前未检测到系统代理，请开启 Clash / VPN 系统代理");

    expect(
      downCard({
        marketUnavailable: true,
        marketUnavailableDetail: "行情探测请求超时",
        marketEgress: { mode: "proxy", proxy_url: "http://127.0.0.1:7890" },
      }).hint,
    ).toBe("已走系统代理但未能连通，请检查 Clash 运行状态或切换节点");
  });
});
