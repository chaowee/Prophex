import type { CandleSignalName, MarketDataSource, MarketLevelKind } from "@/generated/gateway-contracts";
import { fetchGatewayJson, type ErrorFact } from "@/ui/lib/gateway-client";
import type { MarketLevel } from "@/ui/patterns/chart-panel/chart-types";

/** 九条末根信号的方向：只有两个吞没自带方向，其余一律 none（网关词表逐字镜像）。 */
type CandleSignalDirection = "up" | "down" | "none";

export type ObjectiveFactsSignal = {
  name: CandleSignalName;
  active: boolean;
  direction: CandleSignalDirection;
};

/** 一档客观背景：POC/VAH/VAL + 九条末根信号 + as-of/来源。 */
export type LaneFacts = {
  timeframe: string;
  asOf: string | null;
  dataSource: MarketDataSource;
  levels: MarketLevel[];
  unavailableLevels: MarketLevelKind[];
  signals: ObjectiveFactsSignal[];
};

export type LaneFactsResult = {
  lanes: Map<string, LaneFacts>;
  unavailable: string[];
};

/** 一档或多档事实的只读集合：识别页用于位置徽章，技术输入用于背景审计。 */
export type LaneFactsCollection = {
  lanes: ReadonlyMap<string, LaneFacts>;
  unavailable: readonly string[];
  loading: boolean;
  /** 读取失败的事实：渲染点按当前界面语言组装。 */
  error: ErrorFact | null;
  retry?: () => void;
};

type LaneFactsPayload = {
  timeframe: string;
  as_of: string | null;
  data_source: MarketDataSource;
  levels: MarketLevel[];
  unavailable_levels?: MarketLevelKind[];
  candle_signals: ObjectiveFactsSignal[];
};

/**
 * 按周期读取客观背景（`GET /api/v1/market/symbol/{symbol}/facts`）。
 *
 * 前端不算位、不算信号：POC/VAH/VAL 的窗口、九条信号与 as-of 都是网关那一侧的事实。
 * 某一档取不到只会在 `unavailable` 里点名，不把整页升级成故障。
 */
export async function loadLaneFacts(input: {
  symbol: string;
  timeframes: readonly string[];
  signal?: AbortSignal;
}): Promise<LaneFactsResult> {
  const params = new URLSearchParams({ symbol: input.symbol });
  for (const timeframe of input.timeframes) params.append("timeframes", timeframe);
  const init: RequestInit & { signal?: AbortSignal } = {};
  if (input.signal) init.signal = input.signal;
  const response = await fetchGatewayJson<{
    items: LaneFactsPayload[];
    unavailable?: string[];
  }>(`/api/v1/market/symbol/${encodeURIComponent(input.symbol)}/facts?${params.toString()}`, init);
  const lanes = new Map<string, LaneFacts>();
  for (const item of response.items) {
    lanes.set(item.timeframe, {
      timeframe: item.timeframe,
      asOf: item.as_of,
      dataSource: item.data_source,
      levels: item.levels,
      unavailableLevels: item.unavailable_levels ?? [],
      signals: item.candle_signals,
    });
  }
  return { lanes, unavailable: response.unavailable ?? [] };
}
