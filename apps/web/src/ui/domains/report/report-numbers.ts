/**
 * 报告页的数值显示：载荷保留全精度（可追溯链不破），只在渲染这一步统一成读得清的形态。
 *
 * 一把尺子：绝对值 **≥ 1 留两位小数**（成列对齐，尾随零照留），**< 1 按有效数字放宽**——沿用
 * `position_service._fmt` 那条先例（两位装不下就多给几位），所以资金费率 `0.00010000` 读作
 * `0.0001`、溢价指数 `0.00001152` 不被抹成 `0.00`。
 *
 * 取舍走**十进制半进位**（从数字串直接进位，不用 `toFixed` 的二进制近似）：`62202.5750` 读作
 * `62202.58`，而不是 `toFixed(2)` 会给的 `62202.57`。
 *
 * 非数值串（`62.5%`、`up`）原样返回；`facts` / `digest` 短句 / `basis` 说明句**一律不进这里**
 * ——那是模型自由文本，渲染端改写等于重写模型输出，会破坏"正文每个数字都能在字段里找到"。
 */

const NUMERIC = /^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?$/;

/** 区间拆分：两侧都得是纯数值才算区间，`-104.17` 与 `1.2e-5` 不会被误拆。 */
const RANGE =
  /^\s*([+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([-–—~]|\.\.)\s*([+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*$/;

const PLAIN_MAGNITUDE = /^\d+(?:\.\d+)?$/;
const SCIENTIFIC_MAGNITUDE = /^(\d+)(?:\.(\d+))?[eE]([+-]?\d+)$/;

const MIN_DECIMALS = 2;
const MAX_DECIMALS = 12;
const MAX_EXPANDED_EXPONENT = 30;

function decimalsFor(magnitude: number): number {
  if (magnitude >= 1 || magnitude === 0) return MIN_DECIMALS;
  // <1 时是 4 位有效数字：小数位 = 3 − 数量级，再夹在 2..12。
  const exponent = Math.floor(Math.log10(magnitude));
  return Math.min(MAX_DECIMALS, Math.max(MIN_DECIMALS, 3 - exponent));
}

function expandScientificMagnitude(unsigned: string): string {
  const match = SCIENTIFIC_MAGNITUDE.exec(unsigned);
  if (!match) return unsigned;
  const intPart = match[1] ?? "0";
  const fracPart = match[2] ?? "";
  const exp = Number(match[3]);
  if (!Number.isInteger(exp) || Math.abs(exp) > MAX_EXPANDED_EXPONENT) return unsigned;
  const digits = `${intPart}${fracPart}`;
  const decimalPos = intPart.length + exp;
  if (decimalPos <= 0) {
    return `0.${"0".repeat(-decimalPos)}${digits}`;
  }
  if (decimalPos >= digits.length) {
    return `${digits}${"0".repeat(decimalPos - digits.length)}`;
  }
  return `${digits.slice(0, decimalPos)}.${digits.slice(decimalPos)}`;
}

/** 十进制半进位到 `decimals` 位（`unsigned` 是去掉符号的数字串，只含数字与一个小数点）。 */
function roundHalfUp(unsigned: string, decimals: number): string {
  const [integer = "0", fraction = ""] = unsigned.split(".");
  const kept = fraction.padEnd(decimals, "0").slice(0, decimals);
  let scaled = BigInt(`${integer}${kept}`);
  if (fraction.length > decimals && Number(fraction[decimals]) >= 5) scaled += BigInt(1);
  const digits = scaled.toString().padStart(decimals + 1, "0");
  const cut = digits.length - decimals;
  return `${digits.slice(0, cut)}.${digits.slice(cut)}`;
}

function groupThousands(fixed: string): string {
  const [integer = "0", fraction] = fixed.split(".");
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return fraction !== undefined ? `${grouped}.${fraction}` : grouped;
}

function toDisplayString(unsigned: string, negative: boolean): string {
  const plain = expandScientificMagnitude(unsigned);
  const value = Number(plain);
  if (value === 0) return "0";
  const decimals = decimalsFor(value);
  let fixed = PLAIN_MAGNITUDE.test(plain) ? roundHalfUp(plain, decimals) : value.toFixed(decimals);
  let roundedMagnitude = Number(fixed);
  if (roundedMagnitude === 0) return "0";
  // 像 0.99999 按 4 位半进位后跨过 1（变成 1.0000），统一按 ≥1 的两位小数口径重新进位输出 1.00。
  if (roundedMagnitude >= 1 && decimals !== MIN_DECIMALS) {
    fixed = PLAIN_MAGNITUDE.test(plain) ? roundHalfUp(plain, MIN_DECIMALS) : value.toFixed(MIN_DECIMALS);
    roundedMagnitude = Number(fixed);
  }
  const sign = negative && roundedMagnitude !== 0 ? "-" : "";
  const formatted = roundedMagnitude >= 1000 ? groupThousands(fixed) : fixed;
  return roundedMagnitude >= 1 ? `${sign}${formatted}` : `${sign}${formatted}`.replace(/\.?0+$/, "");
}

function formatNumeric(value: number): string {
  if (value === 0) return "0";
  const magnitude = Math.abs(value);
  return toDisplayString(String(magnitude), value < 0);
}

function formatDecimalString(text: string): string {
  const clean = text.replace(/,/g, "");
  const negative = clean.startsWith("-");
  const unsigned = negative || clean.startsWith("+") ? clean.slice(1) : clean;
  return toDisplayString(unsigned, negative);
}

export function formatReportNumber(raw: string | number | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  if (typeof raw === "number") return Number.isFinite(raw) ? formatNumeric(raw) : String(raw);
  if (!NUMERIC.test(raw.trim())) return raw;
  return formatDecimalString(raw.trim());
}

/** 「观察区 / 入场区」这类区间：拆开各自格式化；连接号统一 en dash，不再随源串漂移。 */
export function formatReportRange(raw: string | null | undefined): string {
  if (raw === null || raw === undefined) return "";
  const match = RANGE.exec(raw);
  if (!match) return formatReportNumber(raw);
  const start = match[1];
  const end = match[3];
  if (start === undefined || end === undefined) return formatReportNumber(raw);
  return `${formatReportNumber(start)} – ${formatReportNumber(end)}`;
}

const RANGE_SEPARATOR = /\s*(?:–|—|\.\.|~)\s*|(?<![eE])-(?=\s*\d)/;

/**
 * 报告页唯一的“入场区 / 观察区”解析：区间 → 单值 → 可选的 hint 回退。
 *
 * 先按整串 `RANGE` 匹配，避免把科学计数法里的 `e-5` 当成区间分隔符。
 */
export function parseReportPriceRange(
  raw: string | null | undefined,
  fallback?: string | null,
): [string, string] | null {
  const text = (raw ?? "").replace(/,/g, "").trim();
  if (!text) return singlePrice(fallback);
  const whole = RANGE.exec(text);
  if (whole) {
    const startText = whole[1]!.replace(/,/g, "");
    const endText = whole[3]!.replace(/,/g, "");
    const startVal = Number(startText);
    const endVal = Number(endText);
    if (Number.isFinite(startVal) && Number.isFinite(endVal) && startVal > 0 && endVal > 0) {
      return startVal <= endVal ? [startText, endText] : [endText, startText];
    }
    return singlePrice(fallback);
  }
  if (NUMERIC.test(text)) {
    const numericVal = Number(text);
    return Number.isFinite(numericVal) && numericVal > 0 ? [text, text] : singlePrice(fallback);
  }
  const parts = text
    .split(RANGE_SEPARATOR)
    .map((part) => Number(part.trim()))
    .filter((value) => Number.isFinite(value) && value > 0);
  if (parts.length >= 2) {
    const low = Math.min(...parts);
    const high = Math.max(...parts);
    return [String(low), String(high)];
  }
  if (parts.length === 1) return [String(parts[0]!), String(parts[0]!)];
  return singlePrice(fallback);
}

function singlePrice(raw: string | null | undefined): [string, string] | null {
  const value = Number((raw ?? "").replace(/,/g, "").trim());
  return Number.isFinite(value) && value > 0 ? [String(value), String(value)] : null;
}

/** 实盘核验 R 值统一格式化：正数补 `+` 号，UI 与 Markdown 导出共用。 */
export function formatSignedR(value: string | null | undefined): string | null {
  if (!value) return null;
  const num = Number(value);
  if (!Number.isFinite(num)) return `${value}R`;
  return `${num > 0 ? "+" : ""}${value}R`;
}

/** 分位值钳位至 0–100，异常字符串返回 null。 */
export function clampPercentile(raw: string | null | undefined): number | null {
  if (raw === null || raw === undefined || raw.trim() === "") return null;
  const value = Number(raw);
  if (!Number.isFinite(value)) return null;
  return Math.min(100, Math.max(0, value));
}
