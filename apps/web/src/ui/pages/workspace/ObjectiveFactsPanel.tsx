import { useState } from "react";
import { Check } from "lucide-react";

import { formatErrorFact } from "@/ui/lib/gateway-client";
import { currentUiLanguage, joinList, useT, zhKey } from "@/ui/lib/i18n/ui-language";
import { MARKET_LEVEL_LABELS } from "@/ui/patterns/chart-panel/chart-level-marks";
import { Button } from "@/ui/primitives/button";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { timeframeOptionLabel } from "./constants";
import type { LaneFactsCollection } from "./facts-client";
import type { CandleSignalName } from "@/generated/gateway-contracts";
import { MarketLevelRows } from "./market-level-rows";
import { MARKET_DATA_SOURCE_LABELS } from "./workspace-labels";

type BackgroundTimeframe = {
  timeframe: string;
  role: "main" | "reference" | "objective";
};

const SIGNAL_LABELS: Record<CandleSignalName, string> = {
  inside_bar: "内包",
  outside_bar: "外包",
  long_upper_wick: "长上影",
  long_lower_wick: "长下影",
  close_near_high: "收近高",
  close_near_low: "收近低",
  bullish_engulfing: "看涨吞没",
  bearish_engulfing: "看跌吞没",
  doji: "十字星",
};

/**
 * 这一格是技术输入的客观背景：分析主周期 + 参考周期的当前读数。
 *
 * 只读：POC/VAH/VAL 与九条末根信号都不是候选，也没有钉住/定位动作。
 * 版式是平铺的读数行与 3×3 信号网格，不再借用建议栏的卡片。
 */
export function ObjectiveFactsPanel({
  timeframes,
  facts,
  note = zhKey("当前读数；分析运行时会重新取快照。"),
}: {
  timeframes: readonly BackgroundTimeframe[];
  facts: LaneFactsCollection;
  note?: string;
}) {
  const t = useT();
  const [selectedLane, setSelectedLane] = useState<string>(timeframes[0]?.timeframe ?? "");
  const activeTimeframe = timeframes.some((item) => item.timeframe === selectedLane)
    ? selectedLane
    : (timeframes[0]?.timeframe ?? "");
  const selected = facts.lanes.get(activeTimeframe);
  const unavailableHere = facts.unavailable.includes(activeTimeframe);

  return (
    <div className="objective-facts">
      <div className="objective-facts__periods">
        <span className="objective-facts__periods-label">{t("背景周期")}</span>
        <div className="objective-facts__period-buttons" role="group" aria-label={t("背景周期")}>
          {timeframes.map((item) => (
            <Button
              key={item.timeframe}
              aria-pressed={activeTimeframe === item.timeframe}
              onClick={() => setSelectedLane(item.timeframe)}
              size="dense"
              variant={activeTimeframe === item.timeframe ? "solid" : "ghost"}
            >
              {timeframeOptionLabel(item.timeframe)} ·{" "}
              {item.role === "main" ? t("主") : item.role === "objective" ? t("目标") : t("参考")}
            </Button>
          ))}
        </div>
      </div>

      {facts.loading ? (
        <p className="objective-facts__note" role="status">
          {t("正在读取背景…")}
        </p>
      ) : null}
      {facts.error ? (
        <p className="objective-facts__error" role="alert">
          <span>{formatErrorFact(facts.error)}</span>
          {facts.retry ? (
            <Button onClick={facts.retry} size="dense" variant="quiet">
              {t("重试")}
            </Button>
          ) : null}
        </p>
      ) : null}
      {!facts.error && facts.unavailable.length > 0 ? (
        <p className="objective-facts__note">
          {unavailableHere
            ? t("这一档这一次取不到背景；未读到的档：{list}。", {
                list: joinList(currentUiLanguage(), facts.unavailable.map(timeframeOptionLabel)),
              })
            : t("未读到的档：{list}。", {
                list: joinList(currentUiLanguage(), facts.unavailable.map(timeframeOptionLabel)),
              })}
        </p>
      ) : null}

      {selected ? (
        <>
          <p className="objective-facts__meta">
            {t("截至 {time}", { time: formatTimestampOrDash(selected.asOf) })} ·{" "}
            {timeframeOptionLabel(selected.timeframe)} · {t(MARKET_DATA_SOURCE_LABELS[selected.dataSource])}
          </p>

          <div className="objective-facts__readouts">
            <div className="objective-facts__column">
              <MarketLevelRows levels={selected.levels} />

              {selected.unavailableLevels.length > 0 ? (
                <p className="objective-facts__note">
                  {t("位族：{levels}", {
                    levels: joinList(
                      currentUiLanguage(),
                      selected.unavailableLevels.map((kind) => t(MARKET_LEVEL_LABELS[kind])),
                    ),
                  })}
                  {t("这一次算不出来。")}
                </p>
              ) : null}
            </div>

            <section className="objective-facts__block" aria-label={t("末根 K 线")}>
              <div className="objective-facts__block-head">
                <strong>{t("末根 K 线")}</strong>
                <span>
                  {selected.signals.length > 0 ? t("{count} 条", { count: selected.signals.length }) : t("未读到")}
                </span>
              </div>
              {selected.signals.length === 0 ? (
                <p className="objective-facts__note">{t("这一次没有读到末根信号。")}</p>
              ) : (
                <ul className="objective-facts__signals">
                  {selected.signals.map((signal) => (
                    <li
                      key={signal.name}
                      aria-label={t("{label} {state}", {
                        label: t(SIGNAL_LABELS[signal.name]),
                        state: signal.active ? t("成立") : t("不成立"),
                      })}
                      className={signal.active ? "objective-facts__signal is-active" : "objective-facts__signal"}
                    >
                      <span>{t(SIGNAL_LABELS[signal.name])}</span>
                      {signal.active ? <Check aria-hidden size={12} strokeWidth={2.5} /> : null}
                    </li>
                  ))}
                </ul>
              )}
              <p className="objective-facts__note">{t("只描述该档末根已收盘 K 线；加粗并勾选为成立项。")}</p>
            </section>
          </div>

          <p className="objective-facts__note">{t(note)}</p>
        </>
      ) : null}
    </div>
  );
}
