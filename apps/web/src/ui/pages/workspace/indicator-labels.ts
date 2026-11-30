/** 对照表里的序列键 → 中文名。
 *
 * **单独一处**：核对表用它渲染每一行的名字，清单用它把"有对照"的那几行读成中文
 * （`ema12` → EMA12）。放在组件文件里会让那个文件同时导出组件与非组件，多出一条 react-refresh
 * 告警——本仓只允许既有的那两条（`chart-object-editor-modal.tsx`）。
 */
const INDICATOR_LABELS: Record<string, string> = {
  ema12: "EMA12",
  ema20: "EMA20",
  ema50: "EMA50",
  ema144: "EMA144",
  ema169: "EMA169",
  ema200: "EMA200",
  macd_line: "MACD线",
  macd_signal: "MACD信号",
  macd_histogram: "MACD柱",
  rsi: "RSI",
  atr: "ATR",
  adx: "ADX",
  adxr: "ADXR",
  plus_di: "+DI",
  minus_di: "-DI",
  bb_mid: "布林中轨",
  bb_upper: "布林上轨",
  bb_lower: "布林下轨",
  vwap_mid: "VWAP",
  vwap_upper: "VWAP上轨",
  vwap_lower: "VWAP下轨",
  kc_mid: "肯特纳中轨",
  kc_upper: "肯特纳上轨",
  kc_lower: "肯特纳下轨",
  dc_mid: "唐奇安中轨",
  dc_upper: "唐奇安上轨",
  dc_lower: "唐奇安下轨",
  ma60: "MA60",
  ma120: "MA120",
  ma200: "MA200",
  ma360: "MA360",
  ma540: "MA540",
  ichimoku_tenkan: "一目转换线",
  ichimoku_kijun: "一目基准线",
  ichimoku_senkou_a: "一目先行带A",
  ichimoku_senkou_b: "一目先行带B",
  sar: "SAR",
  bbi: "BBI",
  supertrend: "SuperTrend",
  trix: "TRIX",
  ma_trix: "MATRIX",
  dma: "DMA",
  ama: "AMA",
  stoch_rsi_k: "StochRSI-K",
  stoch_rsi_d: "StochRSI-D",
  mfi: "MFI",
  kdj_k: "KDJ-K",
  kdj_d: "KDJ-D",
  kdj_j: "KDJ-J",
  cci: "CCI",
  roc: "ROC",
  ma_roc: "MAROC",
  mtm: "MTM",
  ma_mtm: "MAMTM",
  psy: "PSY",
  ma_psy: "MAPSY",
  cr: "CR",
  cr_ma1: "CR-MA1",
  cr_ma2: "CR-MA2",
  cr_ma3: "CR-MA3",
  cr_ma4: "CR-MA4",
  br: "BR",
  ar: "AR",
  emv: "EMV",
  ma_emv: "MAEMV",
  ao: "AO",
  volume: "VOL",
  cvd_delta: "CVD-Delta",
  cvd: "CVD",
  obv: "OBV",
  vr: "VR",
  ma_vr: "MAVR",
  pvt: "PVT",
};

const DYNAMIC_LABEL_PATTERNS: ReadonlyArray<[RegExp, (match: RegExpExecArray) => string]> = [
  [/^ma(\d+)$/, (m) => `MA${m[1]}`],
  [/^ema(\d+)$/, (m) => `EMA${m[1]}`],
  [/^sma\((\d+),(\d+)\)$/, (m) => `SMA(${m[1]},${m[2]})`],
  [/^rsi(\d+)$/, (m) => `RSI${m[1]}`],
  [/^wr(\d+)$/, (m) => `WR${m[1]}`],
  [/^bias(\d+)$/, (m) => `BIAS${m[1]}`],
  [/^vol_ma(\d+)$/, (m) => `VOL-MA${m[1]}`],
  [/^ma_cvd(\d+)$/, (m) => `MACVD${m[1]}`],
  [/^ma_obv(\d+)$/, (m) => `MAOBV${m[1]}`],
  [/^atr(\d+)$/, (m) => `ATR${m[1]}`],
];

/** 认不出就原样回显键名（不编一个中文名）。 */
export function indicatorLabel(key: string): string {
  const exact = INDICATOR_LABELS[key];
  if (exact) return exact;
  for (const [pattern, format] of DYNAMIC_LABEL_PATTERNS) {
    const match = pattern.exec(key);
    if (match) return format(match);
  }
  return key;
}
