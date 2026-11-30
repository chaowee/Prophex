import { describe, expect, it } from "vitest";

import {
  MARKET_ACCESS_FORBIDDEN_NOTICE,
  MARKET_REGION_RESTRICTED_NOTICE,
  actionableMarketBlockFact,
  formatMarketDiagnosticDetail,
  isUpstreamRespondedFailure,
} from "./market-diagnostics";
import {
  formatDiagnosticsCheckLabel,
  formatEventAction,
  formatPersonaLabel,
  formatProgressNote,
  formatSignalCategory,
  formatSignalDirectionLabel,
  formatSignalIndicator,
  formatSignalStrength,
  formatStageLabel,
  formatTimestampOrDash,
} from "./presentation";

describe("signal / persona / event presentation mappers", () => {
  it("maps signal categories to Chinese", () => {
    expect(formatSignalCategory("trend")).toBe("趋势");
    expect(formatSignalCategory("momentum")).toBe("动量");
    expect(formatSignalCategory("structure")).toBe("结构");
    expect(formatSignalCategory("volume")).toBe("量能");
    expect(formatSignalCategory("sentiment")).toBe("情绪");
    expect(formatSignalCategory("unknown")).toBe("unknown");
  });

  it("maps known signal indicators and falls back to the raw key", () => {
    expect(formatSignalIndicator("rsi")).toBe("RSI");
    expect(formatSignalIndicator("macd")).toBe("MACD");
    expect(formatSignalIndicator("ema_stack")).toBe("均线排列");
    expect(formatSignalIndicator("sentiment_direction")).toBe("情绪方向");
    expect(formatSignalIndicator("custom_metric")).toBe("custom_metric");
  });

  it("maps signal strength and direction labels", () => {
    expect(formatSignalStrength("strong")).toBe("强");
    expect(formatSignalStrength("moderate")).toBe("中");
    expect(formatSignalStrength("weak")).toBe("弱");
    expect(formatSignalStrength(null)).toBe("未评估");
    expect(formatSignalStrength(undefined)).toBe("未评估");
    expect(formatSignalDirectionLabel("bullish")).toBe("多");
    expect(formatSignalDirectionLabel("long")).toBe("多");
    expect(formatSignalDirectionLabel("bearish")).toBe("空");
    expect(formatSignalDirectionLabel("short")).toBe("空");
    expect(formatSignalDirectionLabel("neutral")).toBe("中性");
  });

  it("maps persona and event action labels", () => {
    expect(formatPersonaLabel("Technical")).toBe("技术面");
    expect(formatPersonaLabel("Sentiment")).toBe("情绪面");
    expect(formatPersonaLabel("Long")).toBe("多头");
    expect(formatPersonaLabel("Short")).toBe("空头");
    expect(formatPersonaLabel("Judge")).toBe("裁决");
    expect(formatPersonaLabel("FinalReporter")).toBe("终稿报告");
    // 这十六个是网关实际发出的 event_type 常量。少登记一个，英文常量就直接进运行时间线。
    const emitted: Record<string, string> = {
      stage_started: "开始",
      stage_completed: "完成",
      stage_degraded: "降级",
      stage_progress: "进度",
      workflow_started: "启动",
      workflow_timeout: "超时",
      workflow_restarted: "重试",
      stage_failed: "阶段失败",
      debate_round_completed: "辩论轮次完成",
      report_updated: "报告已更新",
      workflow_completed: "工作流完成",
      workflow_failed: "工作流失败",
      workflow_cancelled: "已取消",
      workflow_cancelling: "正在取消",
      market_connection_lost: "行情连接中断",
      market_connection_restored: "行情连接恢复",
    };
    for (const [eventType, label] of Object.entries(emitted)) {
      expect(formatEventAction(eventType)).toBe(label);
    }
  });

  it("passes an unregistered event type through instead of inventing a label", () => {
    expect(formatEventAction("brand_new_event")).toBe("brand_new_event");
  });

  it("labels the debate stage used by the step bar", () => {
    expect(formatStageLabel("debate")).toBe("多空辩论");
    expect(formatStageLabel("long_round_1")).toBe("第1轮多头论证");
    expect(formatStageLabel("technical_facts")).toBe("生成技术事实");
  });
});

describe("formatTimestampOrDash", () => {
  it("renders a local, zero-padded ISO-like shape instead of the machine's locale string", () => {
    // 形状固定：`toLocaleString` 会随机器 locale 印成 `2026/9/13 8:10:00` 之类的样子；
    // 本地时区取参数里的本地时刻，所以断言与运行机器的时区无关。
    expect(formatTimestampOrDash(new Date(2026, 8, 13, 8, 10, 0))).toBe("2026-09-13 08:10:00");
    // 秒级保留：日志与探测时刻需要它。
    expect(formatTimestampOrDash(new Date(2026, 0, 5, 9, 3, 7))).toBe("2026-01-05 09:03:07");
  });

  it("gives `--` for missing or unparseable values", () => {
    expect(formatTimestampOrDash(null)).toBe("--");
    expect(formatTimestampOrDash(undefined)).toBe("--");
    expect(formatTimestampOrDash("")).toBe("--");
    expect(formatTimestampOrDash("not-a-date")).toBe("--");
  });
});

describe("formatProgressNote", () => {
  it("maps every note the gateway actually emits so English constants never reach the UI", () => {
    const emitted: Record<string, string> = {
      market_core_loading: "正在加载市场快照",
      market_backfill: "补取分析窗口",
      market_derivatives_waiting: "正在采集衍生品数据",
      market_snapshot_complete: "市场快照已完成",
      market_derivatives_partial: "衍生品数据不完整",
      technical_facts_computing: "正在计算技术事实",
      technical_facts_complete: "技术事实已生成",
    };
    for (const [note, label] of Object.entries(emitted)) {
      expect(formatProgressNote(note)).toBe(label);
    }
  });

  it("returns null for empty input so callers can fall back instead of rendering a blank cell", () => {
    expect(formatProgressNote(null)).toBeNull();
    expect(formatProgressNote(undefined)).toBeNull();
    expect(formatProgressNote("")).toBeNull();
    expect(formatProgressNote("   ")).toBeNull();
  });

  it("passes an unregistered note through instead of inventing a translation", () => {
    expect(formatProgressNote("brand_new_note")).toBe("brand_new_note");
  });
});

describe("formatMarketDiagnosticDetail", () => {
  it("translates the live-stream ticker form", () => {
    expect(formatMarketDiagnosticDetail("fresh live stream ticker")).toBe("实时流正常");
  });

  it("translates the timed live form and keeps the gateway's own timestamp", () => {
    const detail = "fresh live (last_success_at=2026-09-17T10:00:00+00:00)";
    expect(formatMarketDiagnosticDetail(detail)).toBe("实时行情（最近成功：2026-09-17T10:00:00+00:00）");
  });

  it("translates a cached snapshot together with its reason", () => {
    const detail = "cached snapshot (last_success_at=2026-09-17T10:00:00+00:00; refresh pending)";
    expect(formatMarketDiagnosticDetail(detail)).toBe("最近快照（最近成功：2026-09-17T10:00:00+00:00；等待刷新）");
  });

  it("translates each registered reason the gateway can put in a cached snapshot", () => {
    const reasons: Array<[string, string]> = [
      ["Binance snapshot unavailable", "行情快照不可用"],
      ["Binance live probe network_error", "行情探测网络错误"],
      ["Binance live probe request_timeout", "行情探测请求超时"],
    ];
    for (const [reason, label] of reasons) {
      const detail = `cached snapshot (last_success_at=unknown; ${reason})`;
      expect(formatMarketDiagnosticDetail(detail)).toBe(`最近快照（最近成功：unknown；${label}）`);
    }
  });

  it("translates the rate-limit reason without dropping the retry delay", () => {
    const detail = "cached snapshot (last_success_at=unknown; binance_rate_limited_retry_after_60s)";
    expect(formatMarketDiagnosticDetail(detail)).toBe("最近快照（最近成功：unknown；行情限流，60 秒后重试）");
    expect(formatMarketDiagnosticDetail("binance_rate_limited_retry_after_60s")).toBe("行情限流，60 秒后重试");
  });

  it("translates the bare unavailable forms", () => {
    expect(formatMarketDiagnosticDetail("unavailable")).toBe("不可用");
    expect(formatMarketDiagnosticDetail("Binance live client is unavailable")).toBe("行情客户端不可用");
  });

  it("returns null for missing or blank input so callers can fall back", () => {
    expect(formatMarketDiagnosticDetail(null)).toBeNull();
    expect(formatMarketDiagnosticDetail(undefined)).toBeNull();
    expect(formatMarketDiagnosticDetail("")).toBeNull();
    expect(formatMarketDiagnosticDetail("   ")).toBeNull();
  });

  it("translates region restrictions, access blocks, and upstream 5xx codes into actionable copy", () => {
    expect(formatMarketDiagnosticDetail("http_451")).toBe(MARKET_REGION_RESTRICTED_NOTICE);
    expect(formatMarketDiagnosticDetail("Binance region restricted (HTTP 451)")).toBe(MARKET_REGION_RESTRICTED_NOTICE);
    expect(formatMarketDiagnosticDetail("Binance region restricted (HTTP 451)", "en-US")).toContain("HTTP 451");
    expect(formatMarketDiagnosticDetail("http_403")).toBe(MARKET_ACCESS_FORBIDDEN_NOTICE);
    expect(formatMarketDiagnosticDetail("Binance upstream error (HTTP 502)")).toBe(
      "Binance 上游服务响应不可用（HTTP 502）",
    );
    expect(actionableMarketBlockFact("Binance region restricted (HTTP 451)")).toEqual({
      kind: "key",
      zh: MARKET_REGION_RESTRICTED_NOTICE,
    });
    expect(actionableMarketBlockFact("Binance live probe request_timeout")).toBeNull();
    expect(isUpstreamRespondedFailure("http_451")).toBe(true);
    expect(isUpstreamRespondedFailure("Binance live probe request_timeout")).toBe(false);
  });

  it("passes an unregistered detail or reason through instead of inventing a translation", () => {
    // 网关多出一档新形态时必须照实可见，而不是被吞成一句笼统的"不可用"。
    expect(formatMarketDiagnosticDetail("brand new probe state")).toBe("brand new probe state");
    const detail = "cached snapshot (last_success_at=unknown; brand new reason)";
    expect(formatMarketDiagnosticDetail(detail)).toBe("最近快照（最近成功：unknown；brand new reason）");
  });
});

describe("formatDiagnosticsCheckLabel", () => {
  it("maps every check id the gateway actually emits so English ids never reach the UI", () => {
    // 后端 diagnostics_service / readiness_service 实际产出的 id。
    // 此前只映射到 3 个，其余把英文 id 直接带进告警文案
    //（例如 "migration_state：Migration status: failed"）。
    const emitted: Record<string, string> = {
      gateway_runtime: "网关运行",
      settings_integrity: "设置完整性",
      state_directory: "状态目录",
      database_storage: "数据库存储",
      log_file: "日志文件",
      migration_state: "数据库迁移",
      runtime_mode: "运行模式",
      market_live: "市场数据",
      // 与 market_live 正交的那一格：行情流还送不送帧。
      upstream_stream: "上游推送",
      // 当前系统代理与已应用到连接的计划是否一致。
      market_network: "网络出口",
      deepseek_model: "DeepSeek 模型",
    };
    for (const [id, label] of Object.entries(emitted)) {
      expect(formatDiagnosticsCheckLabel(id)).toBe(label);
    }
  });

  it("falls back to the raw id for an unknown check instead of inventing a label", () => {
    expect(formatDiagnosticsCheckLabel("brand_new_check")).toBe("brand_new_check");
  });
});
