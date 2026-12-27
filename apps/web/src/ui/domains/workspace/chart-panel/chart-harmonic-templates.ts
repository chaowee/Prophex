/**
 * 手画谐波的**族判据**：五点量四条腿的比例，逐族比带。
 *
 * 这张表只服务手画图层：它决定"手画的五点够不够得上哪个族"。
 *
 * 键集是**每族自己的**：Shark 不钉 `ab_xa`、5-0 不钉 `cd_bc`、Cypher 的 D 从 XC 量
 * （`cd_xc`）——键不在族里就不参与匹配，也不发明一条没人核对的门槛。
 * `band_tolerance`（0.02）一律加宽区间本身。
 */

import {
  HARMONIC_BANDS,
  HARMONIC_BAND_TOLERANCE,
  type HarmonicFamily,
  type HarmonicRatioKey,
} from "@/generated/gateway-contracts";

export const HARMONIC_FAMILY_LABELS: Record<HarmonicFamily, string> = {
  gartley: "Gartley",
  bat: "Bat",
  butterfly: "Butterfly",
  crab: "Crab",
  deep_crab: "Deep Crab",
  shark: "Shark",
  five_o: "5-0",
  cypher: "Cypher",
};

const HARMONIC_FAMILIES = Object.keys(HARMONIC_BANDS) as HarmonicFamily[];

/** 生效区间：镜像网关 `_widened`——容差一律加宽区间本身，一条规则不分叉。 */
export function harmonicBand(family: HarmonicFamily, key: HarmonicRatioKey): readonly [number, number] | null {
  const band = HARMONIC_BANDS[family][key];
  if (!band) return null;
  return [Math.max(0, band[0] - HARMONIC_BAND_TOLERANCE), band[1] + HARMONIC_BAND_TOLERANCE];
}

export type HarmonicMeasurement = {
  ratios: Partial<Record<HarmonicRatioKey, number>>;
  /** X < A 即看涨结构（X 与 D 同为低点）； null = 五点不构成 X↕A↕B↕C↕D 交替或时间逆序。 */
  bullish: boolean | null;
  /** 已落定锚点的时间戳非严格单调递增时置 true。 */
  nonMonotonicTime?: boolean;
};

/**
 * 量出五点（或已落定的前四点）的比例。几何与网关 `_measure` 同构：腿长取绝对值，
 * `ad_xa` 从 A 起量（写成 |X−D| 会把 0.786 变成 0.214）；`cd_xc` 只在 X 与 C 不同价时给出。
 * 任一基准腿长度为 0 时比例无定义——返回 null，不产出一个看起来像读数的数。
 */
export function measureXabcdLegs(values: Array<{ value?: number; timestamp?: number }>): HarmonicMeasurement | null {
  const [x, a, b, c, d] = values.map((point) => point?.value);
  if (![x, a, b, c].every((value) => Number.isFinite(value)) || !(d === undefined || Number.isFinite(d))) {
    return null;
  }
  const xa = Math.abs(x! - a!);
  const ab = Math.abs(a! - b!);
  const bc = Math.abs(b! - c!);
  if (xa <= 0 || ab <= 0 || bc <= 0) return null;
  const ratios: Partial<Record<HarmonicRatioKey, number>> = {
    ab_xa: ab / xa,
    bc_ab: bc / ab,
  };
  if (Number.isFinite(d)) {
    const cd = Math.abs(c! - d!);
    ratios.cd_bc = cd / bc;
    // D 回撤的是 XA 这条腿，量法从 A 起。
    ratios.ad_xa = Math.abs(a! - d!) / xa;
    const xc = Math.abs(x! - c!);
    if (xc > 0) ratios.cd_xc = cd / xc;
  }
  const activeCount = Number.isFinite(d) ? 5 : 4;
  const timestamps = values.slice(0, activeCount).map((point) => point?.timestamp);
  if (timestamps.every((ts): ts is number => typeof ts === "number" && Number.isFinite(ts))) {
    const monotonic = timestamps.every((ts, idx) => idx === 0 || ts > timestamps[idx - 1]!);
    if (!monotonic) {
      return { ratios, bullish: null, nonMonotonicTime: true };
    }
  }
  const bullish = x! < a! ? true : x! > a! ? false : null;
  if (bullish !== null) {
    const alternates =
      bullish === b! < a! && bullish === c! > b! && (d === undefined || !Number.isFinite(d) || bullish === d! < c!);
    // 交替不成立时比例照实给（纯几何），但方向判 null：族语义不适用于非 XABCD 结构。
    return { ratios, bullish: alternates ? bullish : null };
  }
  return { ratios, bullish: null };
}

/** D 未落定时可量的判据键：族匹配（预览/投影）只看这些。 */
const PARTIAL_RATIO_KEYS: ReadonlySet<HarmonicRatioKey> = new Set<HarmonicRatioKey>(["ab_xa", "bc_ab"]);

function familyMatches(
  family: HarmonicFamily,
  ratios: Partial<Record<HarmonicRatioKey, number>>,
  keys: Iterable<HarmonicRatioKey>,
): boolean {
  return [...keys].every((key) => {
    const band = harmonicBand(family, key);
    const value = ratios[key];
    return band !== null && value !== undefined && band[0] <= value && value <= band[1];
  });
}

/** 逐族比带：`complete=false` 只看 D 之前可量的键（ab_xa / bc_ab），用于绘制中的达标预览与 PRZ 投影。 */
export function matchingHarmonicFamilies(
  measurement: HarmonicMeasurement,
  options: { complete: boolean },
): HarmonicFamily[] {
  if (measurement.bullish === null) return [];
  return HARMONIC_FAMILIES.filter((family) => {
    const keys = options.complete
      ? (Object.keys(HARMONIC_BANDS[family]) as HarmonicRatioKey[])
      : (Object.keys(HARMONIC_BANDS[family]) as HarmonicRatioKey[]).filter((key) => PARTIAL_RATIO_KEYS.has(key));
    return familyMatches(family, measurement.ratios, keys);
  });
}

/** 全部落带外时最近的族：按"超出带边最远的那条键"计偏差（比例），没有族可量时返回 null。 */
export function nearestHarmonicFamily(
  measurement: HarmonicMeasurement,
): { family: HarmonicFamily; overshoot: number } | null {
  let best: { family: HarmonicFamily; overshoot: number } | null = null;
  for (const family of HARMONIC_FAMILIES) {
    const keys = Object.keys(HARMONIC_BANDS[family]) as HarmonicRatioKey[];
    const overshoot = keys.reduce((maximum, key) => {
      const band = harmonicBand(family, key);
      const value = measurement.ratios[key];
      if (band === null || value === undefined) return maximum;
      const outside = value < band[0] ? (band[0] - value) / band[0] : value > band[1] ? (value - band[1]) / band[1] : 0;
      return Math.max(maximum, outside);
    }, 0);
    if (best === null || overshoot < best.overshoot) best = { family, overshoot };
  }
  return best;
}

/** PRZ 投影用的那条键与锚点：Cypher 的 D 从 XC 量（投影自 C），其余族从 XA 量（投影自 A）。 */
export function harmonicProjection(family: HarmonicFamily): { key: "ad_xa" | "cd_xc"; from: "A" | "C" } {
  return HARMONIC_BANDS[family].cd_xc ? { key: "cd_xc", from: "C" } : { key: "ad_xa", from: "A" };
}
