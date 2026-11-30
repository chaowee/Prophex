import type { Chart } from "klinecharts";

import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import type { MarketLevelKind } from "@/generated/gateway-contracts";
import type { MarketLevel } from "./chart-types";
import { TOOL_TO_OVERLAY, toOverlayPoints } from "./chart-panel-runtime";
import { renderReadonlyPreviews } from "./readonly-previews";
import { toReadonlyOverlayStyles } from "./drawing-style";

/**
 * 量分布位的**只读叠加**。
 *
 * 位是**读数**：它们没有 id、没有决定——所以这里与拐点标记同一套纪律
 * （`renderReadonlyPreviews` + 自己的前缀），不绑点击、不出菜单。
 *
 * 画法与落点：POC 是一条**水平线**，VAH/VAL 合成**一条价值区带**（`prophexPriceBand`，与报告
 * 观察区同一形状：横跨全宽、两个价位）。水平线的时间锚取""那一根：价格横跨全宽，时间不
 * 承载语义——与报告观察区同一条口径。
 */

/** 位的显示名：**只在这里写一遍**（网关那边只有机器键，界面这边只有这一份中文）。 */
export const MARKET_LEVEL_LABELS: Record<MarketLevelKind, string> = {
  poc: "POC",
  vah: "价值区上沿",
  val: "价值区下沿",
};

/** 价值区那两条边合成一条带：它们说的是同一件事（价值区在哪），拆成两条看起来像两个价位。 */
export const VALUE_AREA_KINDS: ReadonlySet<MarketLevelKind> = new Set<MarketLevelKind>(["vah", "val"]);

const LEVEL_MARK_PREFIX = "level:";

/** 画法：一条水平线或一条带，两者都只读、都不绑点击。 */
type LevelDrawable = {
  key: string;
  overlayName: string;
  anchors: { time: string; price: string }[];
  note: string;
  signature: string;
};

/** 把读数折成画法（纯函数）：价值区两条边合成一条带，其余一条线一个。 */
export function levelDrawables(
  levels: MarketLevel[],
  anchorTime: string | null,
  language = currentUiLanguage(),
): LevelDrawable[] {
  if (anchorTime === null) return [];
  const drawables: LevelDrawable[] = [];
  const valueArea = levels.filter((level) => VALUE_AREA_KINDS.has(level.kind));
  const vah = valueArea.find((level) => level.kind === "vah");
  const val = valueArea.find((level) => level.kind === "val");
  if (vah && val) {
    drawables.push({
      key: "value-area",
      overlayName: "prophexPriceBand",
      anchors: [
        { time: anchorTime, price: vah.price },
        { time: anchorTime, price: val.price },
      ],
      note: `${levelNote(vah, language)} · ${levelNote(val, language)}`,
      signature: `band|${anchorTime}|${language}|${vah.price}|${val.price}|${vah.state ?? ""}`,
    });
  }
  for (const level of levels) {
    if (VALUE_AREA_KINDS.has(level.kind)) continue;
    drawables.push({
      key: level.kind,
      overlayName: TOOL_TO_OVERLAY.horizontal_line,
      anchors: [{ time: anchorTime, price: level.price }],
      note: levelNote(level, language),
      signature: `line|${anchorTime}|${language}|${level.kind}|${level.price}`,
    });
  }
  return drawables;
}

/** 一条位的说明：名字 + 价 + 窗口事实（量分布族才有后两样：窗口多少根、价值区吃下多少量）。 */
export function levelNote(level: MarketLevel, language = currentUiLanguage()): string {
  const parts = [translate(MARKET_LEVEL_LABELS[level.kind], language), level.price];
  if (level.window_bars !== null) {
    parts.push(translate("窗口 {count} 根", language, { count: level.window_bars }));
  }
  if (level.value_area_pct !== null) {
    parts.push(
      translate("价值区 {percent}%", language, {
        percent: Math.round(level.value_area_pct * 100),
      }),
    );
  }
  if (level.state === "migrated") parts.push(translate("价值区已迁移", language));
  return parts.join(" · ");
}

/** 把这一批位叠到图上；传空数组即按前缀清场，`signatures` 由所在图表实例独立持有。 */
export function renderLevelMarks(
  chart: Chart,
  levels: MarketLevel[],
  anchorTime: string | null,
  signatures: Map<string, string>,
  language = currentUiLanguage(),
): void {
  renderReadonlyPreviews(chart, levelDrawables(levels, anchorTime, language), {
    prefix: LEVEL_MARK_PREFIX,
    keyOf: (drawable) => drawable.key,
    nameOf: (drawable) => drawable.overlayName,
    pointsOf: (drawable) => toOverlayPoints(drawable.anchors),
    stylesOf: () => toReadonlyOverlayStyles({}),
    noteOf: (drawable) => drawable.note,
    signatureOf: (drawable) => drawable.signature,
    signatures,
  });
}
