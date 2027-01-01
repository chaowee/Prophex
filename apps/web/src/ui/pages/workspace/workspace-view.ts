import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

import { TIMEFRAME_OPTIONS, type MarketTimeframe } from "./constants";

const WORKSPACE_VIEW_VERSION = 1;
const DEFAULT_CHART_TIMEFRAME: MarketTimeframe = "1h";

interface WorkspaceViewPreference {
  version: number;
  symbol: string;
  chartTimeframe: MarketTimeframe;
}

const DEFAULT_WORKSPACE_VIEW: WorkspaceViewPreference = {
  version: WORKSPACE_VIEW_VERSION,
  symbol: "",
  chartTimeframe: DEFAULT_CHART_TIMEFRAME,
};

const TIMEFRAME_IDS = new Set<string>(TIMEFRAME_OPTIONS.map((option) => option.id));

function isMarketTimeframe(value: unknown): value is MarketTimeframe {
  return typeof value === "string" && TIMEFRAME_IDS.has(value);
}

export function parseWorkspaceView(value: unknown): WorkspaceViewPreference | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  if (record.version !== WORKSPACE_VIEW_VERSION) return null;
  if (typeof record.symbol !== "string") return null;
  if (!isMarketTimeframe(record.chartTimeframe)) return null;
  return {
    version: WORKSPACE_VIEW_VERSION,
    symbol: record.symbol,
    chartTimeframe: record.chartTimeframe,
  };
}

/** 工作台视图偏好：最后选中的交易对与 K 线周期。 */
export function readWorkspaceView(): WorkspaceViewPreference {
  return parseWorkspaceView(readUiPreferenceRaw("workspace_view")) ?? DEFAULT_WORKSPACE_VIEW;
}

/** 响应式订阅工作台视图偏好（含启动落盘与跨标签页 BroadcastChannel 同步）。 */
export function useWorkspaceView(): WorkspaceViewPreference {
  return useUiPreference("workspace_view", (raw) => parseWorkspaceView(raw) ?? DEFAULT_WORKSPACE_VIEW);
}

export function writeWorkspaceView(patch: Partial<Pick<WorkspaceViewPreference, "symbol" | "chartTimeframe">>): void {
  const current = readWorkspaceView();
  const nextSymbol = patch.symbol ?? current.symbol;
  const nextTimeframe = patch.chartTimeframe ?? current.chartTimeframe;
  if (
    readUiPreferenceRaw("workspace_view") !== undefined &&
    current.symbol === nextSymbol &&
    current.chartTimeframe === nextTimeframe
  ) {
    return;
  }
  void writeUiPreference(
    "workspace_view",
    {
      version: WORKSPACE_VIEW_VERSION,
      symbol: nextSymbol,
      chartTimeframe: nextTimeframe,
    },
    { userInitiated: true },
  );
}
