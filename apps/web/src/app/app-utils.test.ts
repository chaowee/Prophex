import { describe, expect, it } from "vitest";

import {
  buildCriticalAlert,
  buildModelRuntimeLabel,
  buildSidebarSummary,
  isMarketSourceFailure,
  modelRuntimeDotTone,
  shouldCloseReportOnSymbolRemoval,
} from "./app-utils";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import type { DiagnosticsSummaryResponse } from "@/ui/domains/settings/settings-client";

function symbol(overrides: Partial<MarketSymbolsResponseItem>): MarketSymbolsResponseItem {
  return {
    symbol: "BTCUSDT",
    price: "65000.00",
    change_24h: "0.00%",
    analysis_status: "idle",
    direction: null,
    last_conclusion_at: null,
    data_source: "live",
    market_available: true,
    status_message: null,
    status_code: null,
    ...overrides,
  };
}

describe("buildCriticalAlert", () => {
  function summaryWith(check: Partial<DiagnosticsSummaryResponse["checks"][number]>): DiagnosticsSummaryResponse {
    return {
      overall_status: "attention",
      updated_at: "2026-09-21T00:00:00Z",
      checks: [check],
    } as DiagnosticsSummaryResponse;
  }

  it("stays silent when the failing check carries no readable reason", () => {
    // 只剩「标签：」的那半句是在说"这里本该有内容"，不许冒充结论播出去。
    expect(buildCriticalAlert(summaryWith({ check_id: "market_live", status: "fail", detail: undefined }))).toBeNull();
  });

  it("still announces a failure that does carry a reason", () => {
    // 反方向：不能靠"整条都不播"通过上一条——有原因时必须照常说出来。
    const alert = buildCriticalAlert(summaryWith({ check_id: "market_live", status: "fail", detail: "unavailable" }));
    expect(alert).toEqual({ kind: "market_live", detail: "unavailable" });
  });

  it("exempts the model check, which has dedicated standing outlets ", () => {
    // deepseek_model 的 fail 由侧栏模型标签与设置页胶囊常驻播报；告警槽不再重复。
    expect(
      buildCriticalAlert(summaryWith({ check_id: "deepseek_model", status: "fail", detail: "连接失败" })),
    ).toBeNull();
  });

  it("announces the first failing check in server order when several fail", () => {
    // checks 数组序里 upstream_stream 在 market_live 之前：告警播前者，
    // 离线卡按 market_live 成因接手——两个出口各说各的事实。
    const summary = {
      overall_status: "fail",
      updated_at: "2026-09-21T00:00:00Z",
      checks: [
        { check_id: "upstream_stream", status: "fail", detail: "一帧都没收到" },
        { check_id: "market_live", status: "fail", detail: "unavailable" },
      ],
    } as unknown as DiagnosticsSummaryResponse;
    expect(buildCriticalAlert(summary)).toEqual({
      kind: "upstream_stream",
      detail: "一帧都没收到",
    });
  });
});

describe("buildSidebarSummary", () => {
  it("omits an idle placeholder and keeps only actionable analysis state", () => {
    expect(buildSidebarSummary(symbol({}))).toBeNull();
    expect(buildSidebarSummary(symbol({ analysis_status: "running" }))).toBe("分析中");
  });

  it("never puts a conclusion direction on the watchlist, because it varies by analysis timeframe", () => {
    // 同一交易对在 4h 可能"多"、在 1d 可能"空"；自选卡片没有周期，裸方向会被读成
    // 对这个交易对的单向结论。方向只留在报告页。
    for (const direction of ["long", "short", "watch", null] as const) {
      expect(
        buildSidebarSummary(
          symbol({
            analysis_status: "ready",
            direction,
            last_conclusion_at: "2026-07-25T14:30:00+08:00",
          }),
        ),
      ).toMatch(/^已有报告 · \d{2}:\d{2}$/);
    }
    expect(buildSidebarSummary(symbol({ analysis_status: "ready", direction: "long" }))).toBe("已有报告");
  });
});

describe("isMarketSourceFailure", () => {
  function diagnostics(status: "ok" | "attention" | "fail" | null): DiagnosticsSummaryResponse {
    return {
      checks: status === null ? [] : [{ check_id: "market_live", status, label: "行情连接", detail: "d" }],
    } as unknown as DiagnosticsSummaryResponse;
  }

  it("treats only a failing live check as an outage", () => {
    expect(isMarketSourceFailure(diagnostics("fail"))).toBe(true);
  });

  it("does not treat a degraded cached snapshot as an outage", () => {
    // attention = 缓存快照降级但仍可用。把它当成"行情不可用"会误挂离线卡；
    // 降级由工作台的"REST 补洞 · 更新 HH:MM:SS"如实说明，而不是断言行情没了。
    expect(isMarketSourceFailure(diagnostics("attention"))).toBe(false);
    expect(isMarketSourceFailure(diagnostics("ok"))).toBe(false);
  });

  it("does not invent an outage when the check is missing", () => {
    expect(isMarketSourceFailure(diagnostics(null))).toBe(false);
    expect(isMarketSourceFailure(null)).toBe(false);
  });
});

describe("buildModelRuntimeLabel", () => {
  function diagnostics(status: "ok" | "attention" | "fail" | null, reason?: string | null): DiagnosticsSummaryResponse {
    return {
      checks: status === null ? [] : [{ check_id: "deepseek_model", status, label: "DeepSeek", detail: "d", reason }],
    } as unknown as DiagnosticsSummaryResponse;
  }

  it("claims availability only on a currently-ok live check", () => {
    expect(buildModelRuntimeLabel(diagnostics("ok"))).toBe("模型状态可用");
  });

  it("shows a pending label instead of a verdict while the probe has not run", () => {
    // attention = 尚未探测；此时显示"待配置"会把未知当成结论。
    expect(buildModelRuntimeLabel(diagnostics("attention"))).toBe("模型检测中");
  });

  it("separates a failed probe from an unconfigured one", () => {
    // 这三格以前全答"模型待配置"：探测失败被说成没配置，用户就会去设置页填一个本来就有的密钥。
    expect(buildModelRuntimeLabel(diagnostics("fail", "probe_failed"))).toBe("模型连接失败");
    expect(buildModelRuntimeLabel(diagnostics("fail"))).toBe("模型连接失败");
  });

  it("reads an unconfigured model as attention, not failure ", () => {
    // 未配置不算故障：网关发 attention+api_key_missing，侧栏说「模型待配置」；
    // fail 形状只出现在刷新前的过期摘要里，同读作待配置。
    expect(buildModelRuntimeLabel(diagnostics("attention", "api_key_missing"))).toBe("模型待配置");
    expect(buildModelRuntimeLabel(diagnostics("fail", "api_key_missing"))).toBe("模型待配置");
  });

  it("says it does not know when the summary has no model check", () => {
    // 摘要里没这一项 ≠ 配置有问题；"待配置"是一个关于用户设置的结论，这里没资格下。
    expect(buildModelRuntimeLabel(diagnostics(null))).toBe("模型状态未知");
    expect(buildModelRuntimeLabel(null)).toBe("模型状态未知");
  });

  it("maps unified sidebar model runtime labels to accurate dot tones", () => {
    expect(modelRuntimeDotTone("模型状态可用")).toBe("ok");
    expect(modelRuntimeDotTone("模型连接失败")).toBe("error");
    expect(modelRuntimeDotTone("模型待配置")).toBe("warn");
    expect(modelRuntimeDotTone("模型检测中")).toBe("muted");
    expect(modelRuntimeDotTone("模型状态未知")).toBe("muted");
  });
});

describe("shouldCloseReportOnSymbolRemoval", () => {
  it("closes only when the removed symbol is the one the report page is showing", () => {
    expect(shouldCloseReportOnSymbolRemoval("r1", "BTCUSDT", "BTCUSDT")).toBe(true);
    expect(shouldCloseReportOnSymbolRemoval("r1", "BTCUSDT", "ETHUSDT")).toBe(false);
    expect(shouldCloseReportOnSymbolRemoval(null, "BTCUSDT", "BTCUSDT")).toBe(false);
  });
});
