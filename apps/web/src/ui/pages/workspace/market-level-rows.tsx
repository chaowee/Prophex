import { useT } from "@/ui/lib/i18n/ui-language";
import { MARKET_LEVEL_LABELS } from "@/ui/patterns/chart-panel/chart-level-marks";
import type { MarketLevel } from "@/ui/patterns/chart-panel/chart-types";

/**
 * 技术输入「客观背景」的只读读数：一行一个 POC/VAH/VAL。
 *
 * 复用报告页已有的标签/值行配方；窗口与价值区比例提到块头，只写一次。
 * 这里不提供钉住/定位，也不是候选。
 */
export function MarketLevelRows({ levels }: { levels: MarketLevel[] }) {
  const t = useT();
  if (!levels.length) {
    return <p className="objective-facts__note">{t("这一次没有可读的位族。")}</p>;
  }
  const windowBars = levels.find((level) => level.window_bars !== null)?.window_bars ?? null;
  const valueAreaPct = levels.find((level) => level.value_area_pct !== null)?.value_area_pct ?? null;
  const meta = [
    windowBars === null ? null : t("窗口 {count} 根", { count: windowBars }),
    valueAreaPct === null ? null : t("价值区 {percent}%", { percent: Math.round(valueAreaPct * 100) }),
  ]
    .filter((part): part is string => part !== null)
    .join(" · ");

  return (
    <section className="objective-facts__block" aria-label={t("关键位")}>
      <div className="objective-facts__block-head">
        <strong>{t("关键位")}</strong>
        {meta ? <span>{meta}</span> : null}
      </div>
      <dl className="report-page__level-rows">
        {levels.map((level) => (
          <div key={level.kind}>
            <dt>{t(MARKET_LEVEL_LABELS[level.kind])}</dt>
            <dd>
              <span>{level.price}</span>
              {level.state === "migrated" ? <span className="objective-facts__level-state">{t("已迁移")}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
