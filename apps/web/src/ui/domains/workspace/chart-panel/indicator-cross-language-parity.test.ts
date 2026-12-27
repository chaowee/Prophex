import fs from "node:fs";
import path from "node:path";

import { dispose, init, type Chart, type KLineData } from "klinecharts";
import { expect, it } from "vitest";

import { INDICATOR_CATALOG } from "@/generated/gateway-indicator-contracts";

import type { ProphexKLineData } from "./chart-types";
import { calcAtr, calcBoll, calcIchimoku, calcMacd, calcMultiEma, calcSuperTrend } from "./indicator-registry";
import {
  calcAo,
  calcBrar,
  calcCci,
  calcCr,
  calcEmv,
  calcObv,
  calcPvt,
  calcSar,
  calcSmaCn,
} from "./prophex-extra-indicators";
import { calcCvd, calcDc, calcKc, calcMfi, calcStochRsi, calcVwap } from "./prophex-modern-indicators";
import { calcDmi, calcKdj, calcRsiSeries } from "./prophex-parity-indicators";

const BARS = 600;
const SPOT_INDICES = [100, 300, 599] as const;
const ROW_TOLERANCE = 1e-6;

interface ReferenceFixture {
  input: {
    open: number[];
    high: number[];
    low: number[];
    close: number[];
    volume: number[];
    taker_buy_volume: number[];
  };
  catalog: Record<
    string,
    {
      params: number[];
      series: Record<string, Array<number | null>>;
    }
  >;
}

function referenceFixturePath(): string {
  let directory = process.cwd();
  for (let depth = 0; depth < 8; depth += 1) {
    const candidate = path.join(directory, "gateway", "tests", "fixtures", "indicator_reference_vectors.json");
    if (fs.existsSync(candidate)) return candidate;
    const parent = path.dirname(directory);
    if (parent === directory) break;
    directory = parent;
  }
  throw new Error("indicator_reference_vectors.json not found from current working directory");
}

const REFERENCE_FIXTURE = JSON.parse(fs.readFileSync(referenceFixturePath(), "utf8")) as ReferenceFixture;

function referenceBars(): ProphexKLineData[] {
  const { open, high, low, close, volume, taker_buy_volume: takerBuyVolume } = REFERENCE_FIXTURE.input;
  return open.map((value, index) => ({
    timestamp: index * 3600_000,
    open: value,
    high: high[index]!,
    low: low[index]!,
    close: close[index]!,
    volume: volume[index]!,
    takerBuyVolume: takerBuyVolume[index]!,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }));
}

/** 与网关 `test_indicator_parity` 完全一致的确定性 600 根合成序列（含 open 与 takerBuyVolume）。 */
function makeBars(): ProphexKLineData[] {
  const bars: ProphexKLineData[] = [];
  for (let index = 0; index < BARS; index += 1) {
    const middle = 1000.0 + index * 0.35 + 12.0 * Math.sin(index / 7.0) + 4.0 * Math.sin(index / 2.3);
    const spread = 6.0 + 3.0 * ((index % 5) - 2);
    const high = Math.round((middle + Math.abs(spread)) * 10000) / 10000;
    const low = Math.round((middle - Math.abs(spread) * 0.8) * 10000) / 10000;
    const close = Math.round((middle + (index % 2 ? spread : -spread) * 0.2) * 10000) / 10000;
    const open = Math.round((middle - (index % 2 ? spread : -spread) * 0.15) * 10000) / 10000;
    const volume = Math.round((1000.0 + index * 13.7 + 120.0 * Math.abs(Math.sin(index / 5.0))) * 10000) / 10000;
    const takerBuyVolume = Math.round(volume * (0.45 + 0.15 * Math.sin(index / 3.5)) * 10000) / 10000;
    bars.push({ timestamp: index * 3600_000, open, high, low, close, volume, takerBuyVolume });
  }
  return bars;
}

function expectCloseTo(actual: number | undefined, expected: number, label: string, digits = 6) {
  expect(actual, label).toBeDefined();
  expect(actual!, label).toBeCloseTo(expected, digits);
}

function expectOptionalCloseTo(actual: number | undefined, expected: number | undefined, label: string, digits = 6) {
  if (expected === undefined) {
    expect(actual, label).toBeUndefined();
    return;
  }
  expectCloseTo(actual, expected, label, digits);
}

function assertSpotTriplet(
  series: ReadonlyArray<Record<string, number | undefined>>,
  key: string,
  expected: readonly [number | undefined, number | undefined, number | undefined],
  label: string,
  digits = 6,
) {
  SPOT_INDICES.forEach((index, position) => {
    expectOptionalCloseTo(series[index]?.[key], expected[position], `${label}@${index}`, digits);
  });
}

it("keeps ATR / DMI / KDJ / OBV arithmetic aligned with the gateway golden vectors", () => {
  const bars = makeBars();
  const atr = calcAtr(bars, [14]);
  const dmi = calcDmi(bars, [14, 6]);
  const kdj = calcKdj(bars, [9, 3, 3]);
  const obv = calcObv(bars, [30]);

  assertSpotTriplet(atr, "atr", [11.236902530822675, 11.190976078439, 11.971040183042327], "atr");
  assertSpotTriplet(dmi, "pdi", [24.994384114617908, 11.184662684546003, 13.170841106005847], "pdi");
  assertSpotTriplet(dmi, "mdi", [3.0490217164411524, 14.321688222540681, 14.801338583034003], "mdi");
  assertSpotTriplet(dmi, "adx", [54.47930138231772, 23.373059931855902, 35.20063538086387], "adx");
  assertSpotTriplet(dmi, "adxr", [48.65695943254157, 26.639635534658197, 39.325673835029725], "adxr");
  assertSpotTriplet(kdj, "k", [54.74634212857335, 35.13591725464786, 36.0785498668936], "kdj.k");
  assertSpotTriplet(kdj, "d", [57.385794617869074, 34.04632658703028, 36.48260279337368], "kdj.d");
  assertSpotTriplet(kdj, "j", [49.467437149981905, 37.31509858988301, 35.27044401393344], "kdj.j");
  assertSpotTriplet(obv, "obv", [17495.609699999997, 60946.51669999996, 285729.7845], "obv");
  assertSpotTriplet(obv, "maObv", [10864.57765, 65155.05553333334, 277104.5785866667], "maObv");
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

  assertSpotTriplet(ema, "ema1", [1039.8135395732763, 1093.3803994912373, 1208.263850941656], "ema12");
  assertSpotTriplet(ema, "ema2", [undefined, 1079.3351789419205, 1185.470262919498], "ema144");
  assertSpotTriplet(ema, "ema3", [undefined, 1075.1912513469742, 1180.9863924725487], "ema169");
  assertSpotTriplet(ema, "ema4", [undefined, 1069.7198129465821, 1175.4532501990234], "ema200");
  assertSpotTriplet(macd, "dif", [6.096597274704891, -2.1677342861405577, 0.7795135087581002], "macd_line");
  assertSpotTriplet(macd, "dea", [5.362627304668562, -1.0951241562151364, 2.3789449618664467], "macd_signal");
  assertSpotTriplet(macd, "macd", [0.7339699700363287, -1.0726101299254214, -1.5994314531083464], "macd_histogram");
  assertSpotTriplet(boll, "mid", [1033.760145, 1096.059295, 1211.919995], "bb_mid");
  assertSpotTriplet(boll, "up", [1054.6583587232324, 1105.5347479108586, 1221.5187359079473], "bb_upper");
  assertSpotTriplet(boll, "dn", [1012.8619312767676, 1086.5838420891414, 1202.3212540920526], "bb_lower");
  assertSpotTriplet(ichimoku, "tenkan", [1043.85915, 1093.54875, 1207.5223], "tenkan");
  assertSpotTriplet(ichimoku, "kijun", [1031.4033, 1101.63425, 1210.72835], "kijun");
  assertSpotTriplet(ichimoku, "senkouA", [1021.390225, 1098.2871249999998, 1194.3334], "senkouA");
  assertSpotTriplet(ichimoku, "senkouB", [1017.66095, 1092.20895, 1193.63205], "senkouB");
  SPOT_INDICES.forEach((index, position) => {
    const expectedRsi = [66.74160955033125, 41.90152736760458, 46.636542871061586] as const;
    expectCloseTo(rsi[index], expectedRsi[position]!, `rsi@${index}`);
  });
});

it("keeps all 15 remaining Prophex custom indicators aligned with the gateway golden vectors", () => {
  const bars = makeBars();
  assertSpotTriplet(
    calcSuperTrend(bars, [10, 3]),
    "supertrend",
    [1011.4086258913724, 1079.6855467851797, 1188.1345736765625],
    "superTrend",
  );
  assertSpotTriplet(calcSmaCn(bars, [12, 2]), "sma", [1040.3623100785264, 1093.075398952675, 1208.117251153102], "sma");

  const vwap = calcVwap(bars, [20, 2]);
  assertSpotTriplet(vwap, "mid", [1034.4288453150089, 1096.3941471597402, 1212.2786988135356], "vwap.mid");
  assertSpotTriplet(vwap, "up", [1054.7999359397284, 1105.4992650434801, 1221.6644396631837], "vwap.up");
  assertSpotTriplet(vwap, "dn", [1014.0577546902892, 1087.2890292760003, 1202.8929579638875], "vwap.dn");

  const kc = calcKc(bars, [20, 1.5]);
  assertSpotTriplet(kc, "mid", [1035.9279506490025, 1095.0890099102817, 1208.2688034708035], "kc.mid");
  assertSpotTriplet(kc, "up", [1052.831846935633, 1111.9356977333284, 1225.8997274706887], "kc.up");
  assertSpotTriplet(kc, "dn", [1019.024054362372, 1078.242322087235, 1190.6378794709183], "kc.dn");

  const dc = calcDc(bars, [20]);
  assertSpotTriplet(dc, "mid", [1032.54455, 1095.6, 1211.72875], "dc.mid");
  assertSpotTriplet(dc, "up", [1055.4224, 1111.3245, 1230.3249], "dc.up");
  assertSpotTriplet(dc, "dn", [1009.6667, 1079.8755, 1193.1326], "dc.dn");

  assertSpotTriplet(calcSar(bars, [2, 2, 20]), "sar", [1033.8224, 1103.879699456, 1221.433804], "sar");

  const stochRsi = calcStochRsi(bars, [14, 14, 3, 3]);
  assertSpotTriplet(stochRsi, "k", [49.6993689631827, 31.44236958617527, 7.513396409637828], "stochRsi.k");
  assertSpotTriplet(stochRsi, "d", [59.984256180918884, 18.303393725557154, 6.044010312156114], "stochRsi.d");

  assertSpotTriplet(calcMfi(bars, [14]), "mfi", [63.875192725256916, 35.67832901079055, 21.464041459142322], "mfi");
  assertSpotTriplet(calcCci(bars, [20]), "cci", [77.70392344474047, -125.86611433355485, -130.35630702704552], "cci");

  const cr = calcCr(bars, [26, 10, 20, 40, 60]);
  assertSpotTriplet(cr, "cr", [160.00867828748534, 90.4053308120275, 117.49913516687577], "cr");
  assertSpotTriplet(cr, "ma1", [132.81028498774737, 115.46581998508975, 156.0113680892704], "cr.ma1");
  assertSpotTriplet(cr, "ma2", [106.15658934612934, 149.34172763572488, 152.11852235631585], "cr.ma2");
  assertSpotTriplet(cr, "ma3", [133.3827560026972, 129.48042561596318, 125.65846414845971], "cr.ma3");
  assertSpotTriplet(cr, "ma4", [undefined, 131.4875439120304, 123.65739029044514], "cr.ma4");

  const brar = calcBrar(bars, [26]);
  assertSpotTriplet(brar, "br", [176.6133699828692, 100.56984249734467, 128.86065709734672], "brar.br");
  assertSpotTriplet(brar, "ar", [126.70025188916907, 126.70025188916942, 123.44827586206846], "brar.ar");

  const emv = calcEmv(bars, [14, 9]);
  assertSpotTriplet(emv, "emv", [0.1764675183778311, -0.014681473516078855, -0.06397046116467088], "emv");
  assertSpotTriplet(emv, "maEmv", [0.19397168489523603, -0.04693323639680814, -0.020162727375769778], "emv.ma");

  assertSpotTriplet(calcAo(bars, [5, 34]), "ao", [15.899222352941251, -9.554362352941325, -0.8349105882352887], "ao");

  const cvd = calcCvd(bars, [20]);
  assertSpotTriplet(cvd, "delta", [-465.7172, -1715.6825, 1843.448], "cvd.delta");
  assertSpotTriplet(cvd, "cvd", [-14303.4651, -90236.0403, -308930.3573], "cvd");
  assertSpotTriplet(cvd, "maCvd", [-14439.00789, -88208.33934, -301354.997815], "cvd.ma", 5);

  assertSpotTriplet(calcPvt(bars), "pvt", [83.64516081013731, 243.87115411911847, 937.2949915173231], "pvt");
});

function createHeadlessChart(bars: KLineData[]): { chart: Chart; container: HTMLDivElement } {
  const container = document.createElement("div");
  Object.defineProperty(container, "clientWidth", { value: 800, configurable: true });
  Object.defineProperty(container, "clientHeight", { value: 600, configurable: true });
  document.body.appendChild(container);
  const chart = init(container);
  if (!chart) throw new Error("Failed to init headless KLineCharts instance");
  chart.setDataLoader({
    getBars: ({ callback }) => callback(bars, false),
  });
  chart.setSymbol({ ticker: "TEST", pricePrecision: 4, volumePrecision: 4 });
  chart.setPeriod({ span: 1, type: "hour" });
  return { chart, container };
}

async function readBuiltinResult(
  chart: Chart,
  name: string,
  calcParams: number[],
): Promise<ReadonlyArray<Record<string, number | undefined>>> {
  const id = chart.createIndicator({ name, calcParams }, false);
  if (!id) throw new Error(`Failed to create built-in indicator ${name}`);
  await new Promise((resolve) => setTimeout(resolve, 0));
  const found = chart.getIndicators({ id });
  if (!found.length) throw new Error(`Built-in indicator ${name} missing from chart`);
  const result = found[0]!.result as ReadonlyArray<Record<string, number | undefined>>;
  chart.removeIndicator({ id });
  return result;
}

it("keeps all 11 KLineCharts built-in indicators aligned with the gateway golden vectors and covers 35/35 catalog items", async () => {
  const bars = makeBars();
  const canvasProto = HTMLCanvasElement.prototype;
  const origGetContext = canvasProto.getContext;
  const origResizeObserver = globalThis.ResizeObserver;
  // jsdom 没有真实 2D canvas 与 ResizeObserver；提供最小桩以运行 KLineCharts 内置指标 calc()。
  const stubCtx = new Proxy(
    {
      measureText: () => ({ width: 8 }),
      canvas: { width: 800, height: 600 },
    },
    {
      get(target, prop) {
        if (prop in target) return target[prop as keyof typeof target];
        return () => undefined;
      },
    },
  );
  canvasProto.getContext = (() => stubCtx) as unknown as typeof canvasProto.getContext;
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  const { chart, container } = createHeadlessChart(bars);
  try {
    const ma = await readBuiltinResult(chart, "MA", [20, 60, 120]);
    assertSpotTriplet(ma, "ma1", [1033.760145, 1096.059295, 1211.919995], "ma20");
    assertSpotTriplet(ma, "ma2", [1026.1139366666666, 1092.4701016666666, 1200.2152733333335], "ma60");
    assertSpotTriplet(ma, "ma3", [undefined, 1084.2869491666668, 1189.9848866666666], "ma120");

    const bbi = await readBuiltinResult(chart, "BBI", [3, 6, 12, 24]);
    assertSpotTriplet(bbi, "bbi", [1039.795184375, 1093.4182458333335, 1208.2228062499998], "bbi");

    const trix = await readBuiltinResult(chart, "TRIX", [12, 9]);
    assertSpotTriplet(trix, "trix", [0.09825751959164122, -0.036625012538221806, 0.014590937633990483], "trix", 4);
    assertSpotTriplet(trix, "maTrix", [0.08261587743785385, -0.019592201122529428, 0.04108686016006887], "maTrix", 4);

    const dma = await readBuiltinResult(chart, "DMA", [10, 50, 10]);
    assertSpotTriplet(dma, "dma", [14.727162, -1.770456, 7.16942], "dma");
    assertSpotTriplet(dma, "ama", [10.8866562, 1.6458924, 11.385401], "ama");

    const wr = await readBuiltinResult(chart, "WR", [6, 10, 14]);
    assertSpotTriplet(wr, "wr1", [-48.54814814814837, -52.29907407407383, -58.303508759738044], "wr6");
    assertSpotTriplet(wr, "wr2", [-45.34365338464563, -62.32278353719833, -58.303508759738044], "wr10");
    assertSpotTriplet(wr, "wr3", [-33.92098129662105, -63.28449049987871, -58.303508759738044], "wr14");

    const bias = await readBuiltinResult(chart, "BIAS", [6, 12, 24]);
    assertSpotTriplet(bias, "bias1", [0.2108680883351905, -0.09221319566201865, -0.16085313064084025], "bias6");
    assertSpotTriplet(bias, "bias2", [0.3204851776605398, -0.33387472565742893, -0.27858037064414964], "bias12");
    assertSpotTriplet(bias, "bias3", [1.3414121125025074, -0.7731152983664964, -0.5369670017968278], "bias24");

    const roc = await readBuiltinResult(chart, "ROC", [12, 6]);
    assertSpotTriplet(roc, "roc", [1.332885437174902, -0.3221717057426482, -0.7139569941833981], "roc");
    assertSpotTriplet(roc, "maRoc", [1.820465675991913, -0.5554979580040921, -0.787383288831311], "maRoc");

    const mtm = await readBuiltinResult(chart, "MTM", [12, 6]);
    assertSpotTriplet(mtm, "mtm", [13.7446, -3.5236, -8.666], "mtm");
    assertSpotTriplet(mtm, "maMtm", [18.62343333333331, -6.100183333333386, -9.58138333333333], "maMtm");

    const psy = await readBuiltinResult(chart, "PSY", [12, 6]);
    assertSpotTriplet(psy, "psy", [58.333333333333336, 50.0, 50.0], "psy");
    assertSpotTriplet(psy, "maPsy", [69.44444444444443, 50.0, 43.05555555555549], "maPsy");

    const vol = await readBuiltinResult(chart, "VOL", [5, 10, 20]);
    assertSpotTriplet(vol, "volume", [2479.5534, 5146.5773, 9255.1742], "volume");
    assertSpotTriplet(vol, "ma1", [2421.1991, 5112.8766, 9207.59034], "vol_ma5");
    assertSpotTriplet(vol, "ma2", [2365.47897, 5114.58895, 9206.87101], "vol_ma10");
    assertSpotTriplet(vol, "ma3", [2318.18111, 5045.337695, 9141.617125], "vol_ma20");

    const vr = await readBuiltinResult(chart, "VR", [26, 6]);
    assertSpotTriplet(vr, "vr", [160.49846095574446, 99.79823564447986, 135.5631977790787], "vr");
    assertSpotTriplet(vr, "maVr", [162.77109514959946, 100.02310037322941, 135.51518165139416], "maVr");

    const coveredIds = new Set([
      "atr",
      "dmi",
      "kdj",
      "obv",
      "ema",
      "macd",
      "boll",
      "ichimoku",
      "rsi",
      "superTrend",
      "sma",
      "vwap",
      "kc",
      "dc",
      "sar",
      "stochRsi",
      "mfi",
      "cci",
      "cr",
      "brar",
      "emv",
      "ao",
      "cvd",
      "pvt",
      "ma",
      "bbi",
      "trix",
      "dma",
      "wr",
      "bias",
      "roc",
      "mtm",
      "psy",
      "volume",
      "vr",
    ]);
    expect(coveredIds).toEqual(new Set(INDICATOR_CATALOG.map((item) => item.id)));
  } finally {
    dispose(container);
    container.remove();
    canvasProto.getContext = origGetContext;
    globalThis.ResizeObserver = origResizeObserver;
  }
});

type ParityRow = Record<string, number | undefined>;

const SERIES_KEY_MAP: Record<string, Record<string, string>> = {
  ma: { ma20: "ma1", ma60: "ma2", ma120: "ma3" },
  ema: { ema20: "ema1", ema50: "ema2", ema144: "ema3", ema169: "ema4", ema200: "ema5" },
  sma: { "sma(12,2)": "sma" },
  vwap: { vwap_mid: "mid", vwap_upper: "up", vwap_lower: "dn" },
  boll: { bb_mid: "mid", bb_upper: "up", bb_lower: "dn" },
  kc: { kc_mid: "mid", kc_upper: "up", kc_lower: "dn" },
  dc: { dc_mid: "mid", dc_upper: "up", dc_lower: "dn" },
  ichimoku: {
    ichimoku_tenkan: "tenkan",
    ichimoku_kijun: "kijun",
    ichimoku_senkou_a: "senkouA",
    ichimoku_senkou_b: "senkouB",
  },
  sar: { sar: "sar" },
  bbi: { bbi: "bbi" },
  superTrend: { supertrend: "supertrend" },
  atr: { atr: "atr" },
  dmi: { plus_di: "pdi", minus_di: "mdi", adx: "adx", adxr: "adxr" },
  trix: { trix: "trix", ma_trix: "maTrix" },
  dma: { dma: "dma", ama: "ama" },
  macd: { macd_line: "dif", macd_signal: "dea", macd_histogram: "macd" },
  rsi: { rsi: "rsi" },
  stochRsi: { stoch_rsi_k: "k", stoch_rsi_d: "d" },
  mfi: { mfi: "mfi" },
  kdj: { kdj_k: "k", kdj_d: "d", kdj_j: "j" },
  cci: { cci: "cci" },
  wr: { wr6: "wr1", wr10: "wr2", wr14: "wr3" },
  bias: { bias6: "bias1", bias12: "bias2", bias24: "bias3" },
  roc: { roc: "roc", ma_roc: "maRoc" },
  mtm: { mtm: "mtm", ma_mtm: "maMtm" },
  psy: { psy: "psy", ma_psy: "maPsy" },
  cr: { cr: "cr", cr_ma1: "ma1", cr_ma2: "ma2", cr_ma3: "ma3", cr_ma4: "ma4" },
  brar: { br: "br", ar: "ar" },
  emv: { emv: "emv", ma_emv: "maEmv" },
  ao: { ao: "ao" },
  volume: { volume: "volume", vol_ma5: "ma1", vol_ma10: "ma2", vol_ma20: "ma3" },
  cvd: { cvd_delta: "delta", cvd: "cvd", ma_cvd20: "maCvd" },
  obv: { obv: "obv", ma_obv30: "maObv" },
  vr: { vr: "vr", ma_vr: "maVr" },
  pvt: { pvt: "pvt" },
};

const BUILTIN_INDICATORS: Record<string, { name: string }> = {
  ma: { name: "MA" },
  bbi: { name: "BBI" },
  trix: { name: "TRIX" },
  dma: { name: "DMA" },
  wr: { name: "WR" },
  bias: { name: "BIAS" },
  roc: { name: "ROC" },
  mtm: { name: "MTM" },
  psy: { name: "PSY" },
  volume: { name: "VOL" },
  vr: { name: "VR" },
};

function computeCustomSeries(
  id: string,
  params: number[],
  bars: ProphexKLineData[],
): ParityRow[] | Array<number | undefined> {
  switch (id) {
    case "ema":
      return calcMultiEma(bars, params);
    case "sma":
      return calcSmaCn(bars, params);
    case "vwap":
      return calcVwap(bars, params);
    case "boll":
      return calcBoll(bars, params);
    case "kc":
      return calcKc(bars, params);
    case "dc":
      return calcDc(bars, params);
    case "ichimoku":
      return calcIchimoku(bars, params);
    case "sar":
      return calcSar(bars, params);
    case "superTrend":
      return calcSuperTrend(bars, params);
    case "atr":
      return calcAtr(bars, params);
    case "dmi":
      return calcDmi(bars, params);
    case "macd":
      return calcMacd(bars, params);
    case "rsi":
      return calcRsiSeries(
        bars.map((bar) => bar.close),
        params[0]!,
      );
    case "stochRsi":
      return calcStochRsi(bars, params);
    case "mfi":
      return calcMfi(bars, params);
    case "kdj":
      return calcKdj(bars, params);
    case "cci":
      return calcCci(bars, params);
    case "cr":
      return calcCr(bars, params);
    case "brar":
      return calcBrar(bars, params);
    case "emv":
      return calcEmv(bars, params);
    case "ao":
      return calcAo(bars, params);
    case "cvd":
      return calcCvd(bars, params);
    case "obv":
      return calcObv(bars, params);
    case "pvt":
      return calcPvt(bars);
    default:
      throw new Error(`Unknown custom indicator: ${id}`);
  }
}

function parityValue(
  computed: ParityRow[] | Array<number | undefined>,
  indicatorId: string,
  index: number,
  frontendKey: string,
): number | undefined {
  if (indicatorId === "rsi") {
    return (computed as Array<number | undefined>)[index];
  }
  return (computed as ParityRow[])[index]?.[frontendKey];
}

it("matches every one of the 35 catalog indicators row-by-row against the shared fixture", async () => {
  const bars = referenceBars();
  const catalog = REFERENCE_FIXTURE.catalog;
  expect(Object.keys(catalog).sort()).toEqual(Object.keys(SERIES_KEY_MAP).sort());
  const missingKeys = Object.keys(SERIES_KEY_MAP).filter((id) => !(id in catalog));
  expect(missingKeys).toEqual([]);

  const canvasProto = HTMLCanvasElement.prototype;
  const origGetContext = canvasProto.getContext;
  const origResizeObserver = globalThis.ResizeObserver;
  const stubCtx = new Proxy(
    {
      measureText: () => ({ width: 8 }),
      canvas: { width: 800, height: 600 },
    },
    {
      get(target, prop) {
        if (prop in target) return target[prop as keyof typeof target];
        return () => undefined;
      },
    },
  );
  canvasProto.getContext = (() => stubCtx) as unknown as typeof canvasProto.getContext;
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  const { chart, container } = createHeadlessChart(bars);
  const mismatches: string[] = [];
  try {
    for (const [indicatorId, expected] of Object.entries(catalog)) {
      let rows: ParityRow[] | Array<number | undefined>;
      const builtin = BUILTIN_INDICATORS[indicatorId];
      if (builtin) {
        rows = [...(await readBuiltinResult(chart, builtin.name, expected.params))];
      } else {
        rows = computeCustomSeries(indicatorId, expected.params, bars);
      }
      expect(rows.length, `${indicatorId} result length`).toBe(BARS);
      const keyMap = SERIES_KEY_MAP[indicatorId]!;
      expect(Object.keys(keyMap).sort()).toEqual(Object.keys(expected.series).sort());
      for (const [backendKey, frontendKey] of Object.entries(keyMap)) {
        const expectedValues = expected.series[backendKey]!;
        expect(expectedValues.length, `${indicatorId}.${backendKey} fixture length`).toBe(BARS);
        for (let index = 0; index < BARS; index += 1) {
          const expectedValue = expectedValues[index] ?? null;
          const actual = parityValue(rows, indicatorId, index, frontendKey);
          if (expectedValue === null) {
            if (actual !== undefined && actual !== null) {
              mismatches.push(`${indicatorId}.${frontendKey}@${index}: expected empty, got ${actual}`);
            }
          } else if (actual === undefined || actual === null) {
            mismatches.push(`${indicatorId}.${frontendKey}@${index}: missing, expected ${expectedValue}`);
          } else if (Math.abs(actual - expectedValue) > ROW_TOLERANCE) {
            mismatches.push(
              `${indicatorId}.${frontendKey}@${index}: ${actual} != ${expectedValue} (diff ${Math.abs(actual - expectedValue)})`,
            );
          }
        }
      }
    }
    expect(mismatches.slice(0, 80)).toEqual([]);
    expect(mismatches.length, `${mismatches.length} row mismatches`).toBe(0);
  } finally {
    dispose(container);
    container.remove();
    canvasProto.getContext = origGetContext;
    globalThis.ResizeObserver = origResizeObserver;
  }
});
