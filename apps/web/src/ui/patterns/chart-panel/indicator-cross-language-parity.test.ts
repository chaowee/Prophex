import { expect, it } from "vitest";

import { calcObv } from "./prophex-extra-indicators";
import { calcDmi, calcKdj, calcRsiSeries } from "./prophex-parity-indicators";
import { calcAtr, calcBoll, calcIchimoku, calcMacd, calcMultiEma } from "./indicator-registry";

const BARS = 600;
const SPOT_INDICES = [100, 300, 599] as const;

/** 与网关 `test_indicator_parity._series` 相同的确定性合成序列。 */
function makeBars() {
  const bars = [];
  for (let index = 0; index < BARS; index += 1) {
    const middle = 1000.0 + index * 0.35 + 12.0 * Math.sin(index / 7.0) + 4.0 * Math.sin(index / 2.3);
    const spread = 6.0 + 3.0 * ((index % 5) - 2);
    const high = Math.round((middle + Math.abs(spread)) * 10000) / 10000;
    const low = Math.round((middle - Math.abs(spread) * 0.8) * 10000) / 10000;
    const close = Math.round((middle + (index % 2 ? spread : -spread) * 0.2) * 10000) / 10000;
    const volume = Math.round((1000.0 + index * 13.7 + 120.0 * Math.abs(Math.sin(index / 5.0))) * 10000) / 10000;
    bars.push({ timestamp: index * 3600_000, open: close, high, low, close, volume });
  }
  return bars;
}

function expectCloseTo(actual: number | undefined, expected: number, label: string) {
  expect(actual, label).toBeDefined();
  expect(actual!, label).toBeCloseTo(expected, 6);
}

function expectOptionalCloseTo(actual: number | undefined, expected: number | undefined, label: string) {
  if (expected === undefined) {
    expect(actual, label).toBeUndefined();
    return;
  }
  expectCloseTo(actual, expected, label);
}

it("keeps ATR / DMI / KDJ / OBV arithmetic aligned with the gateway golden vectors", () => {
  const bars = makeBars();
  const atr = calcAtr(bars, [14]);
  const dmi = calcDmi(bars, [14, 6]);
  const kdj = calcKdj(bars, [9, 3, 3]);
  const obv = calcObv(bars, [30]);

  const expected = {
    atr: [11.236902530822675, 11.190976078439, 11.971040183042327],
    pdi: [24.994384114617908, 11.184662684546003, 13.170841106005847],
    mdi: [3.0490217164411524, 14.321688222540681, 14.801338583034003],
    adx: [54.47930138231772, 23.373059931855902, 35.20063538086387],
    k: [54.74634212857335, 35.13591725464786, 36.0785498668936],
    d: [57.385794617869074, 34.04632658703028, 36.48260279337368],
    j: [49.467437149981905, 37.31509858988301, 35.27044401393344],
    obv: [17495.609699999997, 60946.51669999996, 285729.7845],
  };

  SPOT_INDICES.forEach((index, position) => {
    expectCloseTo(atr[index]?.atr, expected.atr[position]!, `atr@${index}`);
    expectCloseTo(dmi[index]?.pdi, expected.pdi[position]!, `pdi@${index}`);
    expectCloseTo(dmi[index]?.mdi, expected.mdi[position]!, `mdi@${index}`);
    expectCloseTo(dmi[index]?.adx, expected.adx[position]!, `adx@${index}`);
    expectCloseTo(kdj[index]?.k, expected.k[position]!, `k@${index}`);
    expectCloseTo(kdj[index]?.d, expected.d[position]!, `d@${index}`);
    expectCloseTo(kdj[index]?.j, expected.j[position]!, `j@${index}`);
    expectCloseTo(obv[index]?.obv, expected.obv[position]!, `obv@${index}`);
  });
});

it("keeps EMA / MACD / BOLL / Ichimoku / RSI arithmetic aligned with the gateway golden vectors", () => {
  const bars = makeBars();
  const ema = calcMultiEma(bars, [12, 144, 169, 200]);
  const macd = calcMacd(bars, [12, 26, 9]);
  const boll = calcBoll(bars, [20, 2]);
  const ichimoku = calcIchimoku(bars, [9, 26, 52]);
  const rsi = calcRsiSeries(
    bars.map((bar) => bar.close),
    14,
  );

  const expected = {
    ema12: [1039.8135395732763, 1093.3803994912373, 1208.263850941656],
    ema144: [undefined, 1079.3351789419205, 1185.470262919498],
    ema169: [undefined, 1075.1912513469742, 1180.9863924725487],
    ema200: [undefined, 1069.7198129465821, 1175.4532501990234],
    macdLine: [6.096597274704891, -2.1677342861405577, 0.7795135087581002],
    macdSignal: [5.362627304668562, -1.0951241562151364, 2.3789449618664467],
    macdHistogram: [0.7339699700363287, -1.0726101299254214, -1.5994314531083464],
    bbMid: [1033.760145, 1096.0592950000002, 1211.9199950000002],
    bbUpper: [1054.6583587232324, 1105.5347479108755, 1221.5187359079723],
    bbLower: [1012.8619312767677, 1086.583842089125, 1202.321254092028],
    tenkan: [1043.85915, 1093.54875, 1207.5223],
    kijun: [1031.4033, 1101.63425, 1210.72835],
    rsi: [66.74160955033125, 41.90152736760458, 46.636542871061586],
  };

  SPOT_INDICES.forEach((index, position) => {
    expectCloseTo(ema[index]?.ema1, expected.ema12[position]!, `ema12@${index}`);
    expectOptionalCloseTo(ema[index]?.ema2, expected.ema144[position], `ema144@${index}`);
    expectOptionalCloseTo(ema[index]?.ema3, expected.ema169[position], `ema169@${index}`);
    expectOptionalCloseTo(ema[index]?.ema4, expected.ema200[position], `ema200@${index}`);
    expectCloseTo(macd[index]?.dif, expected.macdLine[position]!, `macd_line@${index}`);
    expectCloseTo(macd[index]?.dea, expected.macdSignal[position]!, `macd_signal@${index}`);
    expectCloseTo(macd[index]?.macd, expected.macdHistogram[position]!, `macd_histogram@${index}`);
    expectCloseTo(boll[index]?.mid, expected.bbMid[position]!, `bb_mid@${index}`);
    expectCloseTo(boll[index]?.up, expected.bbUpper[position]!, `bb_upper@${index}`);
    expectCloseTo(boll[index]?.dn, expected.bbLower[position]!, `bb_lower@${index}`);
    expectCloseTo(ichimoku[index]?.tenkan, expected.tenkan[position]!, `tenkan@${index}`);
    expectCloseTo(ichimoku[index]?.kijun, expected.kijun[position]!, `kijun@${index}`);
    expectCloseTo(rsi[index], expected.rsi[position]!, `rsi@${index}`);
  });
});
