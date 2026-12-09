// 由 `pnpm run contracts:generate` 从 `shared_constants.json` 自动生成，请勿手改。

import type { IndicatorGroup, IndicatorId, IndicatorPane, IndicatorPresetId } from "./gateway-contracts";

export const INDICATOR_MAX_PARAM = 2000;
export interface IndicatorCatalogSpec {
  readonly id: IndicatorId;
  readonly label: string;
  readonly group: IndicatorGroup;
  readonly pane: IndicatorPane;
  readonly min_params: number;
  readonly max_params: number;
  readonly float_slots: readonly number[];
  readonly max_float: number | null;
  readonly default_params: readonly number[];
  readonly supports_divergence: boolean;
}
const INDICATOR_CATALOG_ROWS: ReadonlyArray<
  readonly [
    IndicatorId,
    string,
    IndicatorGroup,
    IndicatorPane,
    number,
    number,
    readonly number[],
    number | null,
    readonly number[],
    boolean,
  ]
> = [
  ["ma", "MA", "trend", "main", 1, 8, [], null, [20, 60, 120], false],
  ["ema", "EMA", "trend", "main", 1, 8, [], null, [20, 50, 144, 169, 200], false],
  ["sma", "SMA", "trend", "main", 2, 2, [], null, [12, 2], false],
  ["vwap", "VWAP", "trend", "main", 2, 2, [1], 50, [20, 2], false],
  ["boll", "BOLL", "trend", "main", 2, 2, [1], 50, [20, 2], false],
  ["kc", "KC", "trend", "main", 2, 2, [1], 50, [20, 1.5], false],
  ["dc", "DC", "trend", "main", 1, 1, [], null, [20], false],
  ["ichimoku", "Ichimoku", "trend", "main", 3, 3, [], null, [9, 26, 52], false],
  ["sar", "SAR", "trend", "main", 3, 3, [0, 1, 2], 100, [2, 2, 20], false],
  ["bbi", "BBI", "trend", "main", 4, 4, [], null, [3, 6, 12, 24], false],
  ["superTrend", "SuperTrend", "trend", "main", 2, 2, [1], 50, [10, 3], false],
  ["atr", "ATR", "trend", "sub", 1, 1, [], null, [14], false],
  ["dmi", "DMI", "trend", "sub", 2, 2, [], null, [14, 6], false],
  ["trix", "TRIX", "trend", "sub", 2, 2, [], null, [12, 9], false],
  ["dma", "DMA", "trend", "sub", 3, 3, [], null, [10, 50, 10], false],
  ["macd", "MACD", "oscillator", "sub", 3, 3, [], null, [12, 26, 9], true],
  ["rsi", "RSI", "oscillator", "sub", 1, 3, [], null, [14], true],
  ["stochRsi", "StochRSI", "oscillator", "sub", 4, 4, [], null, [14, 14, 3, 3], true],
  ["mfi", "MFI", "oscillator", "sub", 1, 1, [], null, [14], true],
  ["kdj", "KDJ", "oscillator", "sub", 3, 3, [], null, [9, 3, 3], true],
  ["cci", "CCI", "oscillator", "sub", 1, 1, [], null, [20], true],
  ["wr", "WR", "oscillator", "sub", 1, 6, [], null, [6, 10, 14], false],
  ["bias", "BIAS", "oscillator", "sub", 1, 6, [], null, [6, 12, 24], false],
  ["roc", "ROC", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["mtm", "MTM", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["psy", "PSY", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["cr", "CR", "oscillator", "sub", 5, 5, [], null, [26, 10, 20, 40, 60], false],
  ["brar", "BRAR", "oscillator", "sub", 1, 1, [], null, [26], false],
  ["emv", "EMV", "oscillator", "sub", 2, 2, [], null, [14, 9], false],
  ["ao", "AO", "oscillator", "sub", 2, 2, [], null, [5, 34], false],
  ["volume", "VOL", "volume", "sub", 0, 6, [], null, [5, 10, 20], false],
  ["cvd", "CVD", "volume", "sub", 0, 1, [], null, [20], true],
  ["obv", "OBV", "volume", "sub", 0, 1, [], null, [30], true],
  ["vr", "VR", "volume", "sub", 2, 2, [], null, [26, 6], true],
  ["pvt", "PVT", "volume", "sub", 0, 0, [], null, [], true],
];
export const INDICATOR_CATALOG: readonly IndicatorCatalogSpec[] = INDICATOR_CATALOG_ROWS.map(
  ([id, label, group, pane, min_params, max_params, float_slots, max_float, default_params, supports_divergence]) => ({
    id,
    label,
    group,
    pane,
    min_params,
    max_params,
    float_slots,
    max_float,
    default_params,
    supports_divergence,
  }),
);
export const PRESET_INDICATORS: ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }> = [
  { type: "ema", params: [20, 50, 144, 169, 200] },
  { type: "vwap", params: [20, 2] },
  { type: "boll", params: [20, 2] },
  { type: "kc", params: [20, 1.5] },
  { type: "macd", params: [12, 26, 9] },
  { type: "rsi", params: [14] },
  { type: "dmi", params: [14, 6] },
  { type: "cvd", params: [20] },
];
export const INDICATOR_PRESETS: Record<
  IndicatorPresetId,
  ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }>
> = {
  balanced: [
    { type: "ema", params: [20, 50, 144, 169, 200] },
    { type: "vwap", params: [20, 2] },
    { type: "boll", params: [20, 2] },
    { type: "kc", params: [20, 1.5] },
    { type: "macd", params: [12, 26, 9] },
    { type: "rsi", params: [14] },
    { type: "dmi", params: [14, 6] },
    { type: "cvd", params: [20] },
  ],
  trend_breakout: [
    { type: "ema", params: [20, 50, 144, 169, 200] },
    { type: "superTrend", params: [10, 3] },
    { type: "dc", params: [20] },
    { type: "atr", params: [14] },
    { type: "dmi", params: [14, 6] },
    { type: "macd", params: [12, 26, 9] },
    { type: "obv", params: [30] },
  ],
  range_reversion: [
    { type: "vwap", params: [20, 2] },
    { type: "boll", params: [20, 2] },
    { type: "rsi", params: [14] },
    { type: "stochRsi", params: [14, 14, 3, 3] },
    { type: "mfi", params: [14] },
    { type: "cci", params: [20] },
    { type: "cvd", params: [20] },
  ],
  orderflow_pa: [
    { type: "ema", params: [20, 200] },
    { type: "vwap", params: [20, 2] },
    { type: "cvd", params: [20] },
    { type: "obv", params: [30] },
  ],
};
