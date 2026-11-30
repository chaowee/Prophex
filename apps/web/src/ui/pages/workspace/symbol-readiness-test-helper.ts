import { buildSymbolReadiness, type SymbolReadiness, type SymbolReadinessInput } from "./symbol-readiness";

/** 测试桩：默认「BTCUSDT 无任务 + 行情 live」，按需覆盖输入。 */
export function readinessFor(overrides: Partial<SymbolReadinessInput> = {}): SymbolReadiness {
  return buildSymbolReadiness({
    symbol: "BTCUSDT",
    seed: { symbol: "BTCUSDT", analysisStatus: "idle", dataSource: "live", marketAvailable: true },
    cachedActiveTask: null,
    task: null,
    taskConfirmed: true,
    taskProbeNotice: null,
    detailSymbol: null,
    detailDataSource: null,
    marketSourceDown: false,
    ...overrides,
  });
}
