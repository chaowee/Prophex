import type { ResearchCockpitResponse, ResearchSyncJob } from "./research-types";
import { RESEARCH_SOURCE_HEALTH_LABELS } from "./research-types";
import { macroPressureTone, type SemanticTone } from "./research-labels";

type TranslateFn = (key: string, params?: Record<string, string | number>) => string;

export interface PulseSummaryModel {
  macroTone: SemanticTone;
  macroMetricHeadline: string;
  macroMeterPct: number | null;
  structureTone: SemanticTone;
  structureHeadline: string;
  structureSub: string;
  structureFlowDelta: number | null;
  analogTone: SemanticTone;
  analogHeadline: string;
  analogSub: string;
  analogBadge: string;
  analogMeterPct: number | null;
  breadthTone: SemanticTone;
  breadthBadge: string;
  breadthHeadline: string;
  breadthSub: string;
  breadthMeterPct: number | null;
}

export function buildPulseSummaryModel(cockpit: ResearchCockpitResponse | null, t: TranslateFn): PulseSummaryModel {
  const macroTone: SemanticTone = macroPressureTone(cockpit?.macro.pressure);
  const nlMetric = cockpit?.macro.metrics.find((m) => m.series_id === "FED_NET_LIQ");
  const tipsMetric = cockpit?.macro.metrics.find((m) => m.series_id === "DFII10");
  const macroMetricHeadline = nlMetric?.value
    ? `${t("净流动性")} ${nlMetric.value} ${nlMetric.unit ?? ""}`.trim()
    : tipsMetric?.value
      ? `10Y TIPS ${tipsMetric.value}%`
      : t("尚未同步");
  const macroMeterPct =
    nlMetric?.percentile_252d !== null && nlMetric?.percentile_252d !== undefined
      ? nlMetric.percentile_252d
      : (tipsMetric?.percentile_252d ?? null);

  const vp = cockpit?.volume_profile;
  const sf = cockpit?.session_flow;
  const structureTone: SemanticTone =
    !vp || vp.status !== "ok"
      ? "neutral"
      : vp.current_in_lvn
        ? "warn"
        : sf?.dominant_side === "buy"
          ? "bull"
          : sf?.dominant_side === "sell"
            ? "bear"
            : "neutral";
  const structureHeadline = (() => {
    if (!vp || vp.status !== "ok" || !vp.poc_price || !vp.current_price) return t("待读取本地筹码");
    if (vp.current_in_lvn) return t("处于 LVN 真空带");
    const gap = ((vp.current_price - vp.poc_price) / vp.poc_price) * 100;
    return `${gap >= 0 ? t("高于") : t("低于")} POC ${Math.abs(gap).toFixed(1)}%`;
  })();
  const structureSub =
    !sf || sf.status !== "ok"
      ? t("主动流数据不足")
      : `${sf.dominant_session ?? t("全时段")} · ${
          sf.dominant_side === "buy" ? t("偏主动买盘") : sf.dominant_side === "sell" ? t("偏主动卖压") : t("多空均衡")
        }`;
  const structureFlowDelta = (() => {
    const sessions = sf?.sessions ?? [];
    if (sf?.status !== "ok" || sessions.length === 0) return null;
    const ratios = sessions
      .map((row) => row.buy_ratio)
      .filter((r): r is number => r !== null && r !== undefined && Number.isFinite(r));
    if (ratios.length === 0) return null;
    return ratios.reduce((acc, v) => acc + v, 0) / ratios.length - 0.5;
  })();

  const an = cockpit?.historical_analogs;
  const analogTone: SemanticTone =
    !an || an.status !== "ok"
      ? "neutral"
      : (an.retest_rate_30d_pct ?? 0) >= 65
        ? "warn"
        : (an.win_rate_30d_pct ?? 0) >= 55
          ? "bull"
          : "neutral";
  const analogHeadline = !an
    ? "--"
    : an.status === "ok" && an.win_rate_30d_pct !== null && an.win_rate_30d_pct !== undefined
      ? t("30D 胜率 {pct}%", { pct: an.win_rate_30d_pct })
      : an.status === "insufficient_history"
        ? t("需补齐 1D 历史")
        : t("样本不足");
  const analogSub = !an
    ? "--"
    : an.status === "ok" && an.retest_rate_30d_pct !== null && an.retest_rate_30d_pct !== undefined
      ? t("{n} 次样本 · 30D 二探率 {retest}%", { n: an.sample_count, retest: an.retest_rate_30d_pct })
      : t("已覆盖 {days} 天日线", { days: an.history_days_covered });
  const analogBadge =
    cockpit?.option_wall.status === "ok" || cockpit?.option_wall.status === "cached"
      ? t("期权就绪")
      : t(RESEARCH_SOURCE_HEALTH_LABELS[cockpit?.option_wall.status ?? "never_synced"]);
  const analogMeterPct = an?.status === "ok" ? (an.win_rate_30d_pct ?? null) : null;

  const br = cockpit?.market_breadth;
  const breadthTone: SemanticTone =
    !br || br.status === "not_scanned"
      ? "neutral"
      : br.status === "region_restricted" || br.status === "rate_limited" || br.status === "upstream_unavailable"
        ? "warn"
        : br.status === "ok" && (br.advancing_pct ?? 0) >= 60
          ? "bull"
          : br.status === "ok" && (br.advancing_pct ?? 100) <= 35
            ? "bear"
            : "neutral";
  const breadthBadge =
    br?.status === "ok"
      ? t("已扫描")
      : br?.status === "region_restricted"
        ? t("出口受限")
        : br?.status === "rate_limited"
          ? t("限流冷却")
          : br?.status === "upstream_unavailable"
            ? t("扫描失败")
            : t("内存按需");
  const breadthHeadline =
    !br || br.status === "not_scanned"
      ? t("尚未扫描")
      : br.status === "ok" && br.advancing_pct !== null && br.advancing_pct !== undefined
        ? t("上涨占比 {pct}%", { pct: br.advancing_pct })
        : br.status === "region_restricted"
          ? t("当前出口受限")
          : br.status === "rate_limited"
            ? t("上游限流冷却")
            : t("扫描失败");
  const breadthSub =
    br?.status === "ok" && br.btc_volume_share_pct !== null && br.btc_volume_share_pct !== undefined
      ? t("BTC 成交占比 {pct}%", { pct: br.btc_volume_share_pct })
      : br?.status === "region_restricted" || br?.status === "rate_limited" || br?.status === "upstream_unavailable"
        ? t("点击重试或检查网络出口")
        : t("按需内存扫描");
  const breadthMeterPct = br?.status === "ok" ? (br.advancing_pct ?? null) : null;

  return {
    macroTone,
    macroMetricHeadline,
    macroMeterPct,
    structureTone,
    structureHeadline,
    structureSub,
    structureFlowDelta,
    analogTone,
    analogHeadline,
    analogSub,
    analogBadge,
    analogMeterPct,
    breadthTone,
    breadthBadge,
    breadthHeadline,
    breadthSub,
    breadthMeterPct,
  };
}

export interface ResearchSyncFeedback {
  tone: "info" | "success" | "warning" | "error";
  text: string;
  key: string;
}

export function describeResearchSyncOutcome(finished: ResearchSyncJob, t: TranslateFn): ResearchSyncFeedback | null {
  if (finished.status === "cancelled") {
    return { tone: "info", text: t("已取消同步任务。"), key: "research-sync" };
  }
  if (finished.kind === "macro") {
    if (finished.status === "failed") {
      return {
        tone: "error",
        text: finished.error_detail
          ? t("外部宏观源同步失败：{detail}", { detail: finished.error_detail })
          : t("全部外部宏观源同步失败，请检查网络出口后重试。"),
        key: "research-sync",
      };
    }
    const sources = finished.result?.macro_sources ?? [];
    const blocked = sources.filter((s) => s.health === "region_restricted").map((s) => s.source.toUpperCase());
    const errored = finished.sources.filter((s) => s.status === "error").map((s) => s.source.toUpperCase());
    const allFresh =
      finished.sources.length > 0 && finished.sources.every((s) => s.status === "skipped" && s.detail === "fresh");
    if (blocked.length > 0) {
      return {
        tone: "warning",
        text: t(
          "宏观数据已同步；{sources} 在当前出口受地区限制（建议切至台湾或非受限欧洲节点后刷新），其余源正常可用。",
          { sources: blocked.join(", ") },
        ),
        key: "research-sync",
      };
    }
    if (errored.length > 0) {
      return {
        tone: "warning",
        text: t("宏观数据同步完成，但 {sources} 失败；点击「刷新外部源」可仅重试失败源。", {
          sources: errored.join(", "),
        }),
        key: "research-sync",
      };
    }
    if (allFresh) {
      return { tone: "info", text: t("外部源已是最新（12 小时内无需重复拉取）。"), key: "research-sync" };
    }
    return { tone: "success", text: t("宏观与期权缓存已更新。"), key: "research-sync" };
  }

  if (finished.kind === "breadth") {
    const br = finished.result?.breadth;
    if (br?.status === "region_restricted") {
      return {
        tone: "error",
        text: t(
          "Binance 合约全市场接口在当前出口受限（HTTP 451），切换至台湾或非受限欧洲节点后可重新扫描；其余本地研究算子不受影响。",
        ),
        key: "research-breadth",
      };
    }
    if (br?.status === "rate_limited") {
      return {
        tone: "error",
        text: t("Binance 合约全市场接口触发限流，请稍后再试或切换代理节点后重扫。"),
        key: "research-breadth",
      };
    }
    if (finished.status === "failed" || br?.status === "upstream_unavailable") {
      const detail = br?.error_detail ?? finished.error_detail;
      return {
        tone: "error",
        text: detail
          ? t("全市场扫描失败：{detail}（请检查网络出口后重试）。", { detail })
          : t("全市场扫描失败，请检查网络出口后重试。"),
        key: "research-breadth",
      };
    }
    return { tone: "success", text: t("全市场广度扫描已完成。"), key: "research-breadth" };
  }

  const dh = finished.result?.daily_history;
  if (finished.status === "failed" || dh?.status === "upstream_unavailable") {
    return {
      tone: "error",
      text: dh?.detail ?? finished.error_detail ?? t("日线全历史补齐失败。"),
      key: "research-fill",
    };
  }
  if (dh) {
    return {
      tone: "success",
      text: t("{symbol} 本地 1D 历史已就绪（共 {days} 天）。", {
        symbol: dh.symbol,
        days: dh.history_days_covered,
      }),
      key: "research-fill",
    };
  }
  return null;
}
