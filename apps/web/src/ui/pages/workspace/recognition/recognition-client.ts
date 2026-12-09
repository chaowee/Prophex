import type {
  RecognitionCategory,
  RecognitionDirection,
  RecognitionIntrabarStatus,
  RecognitionScale,
  RecognitionScanStatus,
  RecognitionState,
} from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import type { ChartAssetDraft } from "@/ui/patterns/chart-panel";

export interface RecognitionItemResponse {
  item_id: string;
  category: RecognitionCategory;
  family: string;
  direction: RecognitionDirection;
  state: RecognitionState;
  title: string;
  freshness_label: string;
  evidence: string;
  confluence_note?: string | null;
  bars_ago: number;
  score: number;
  focus_start_time: string;
  focus_end_time: string;
  reference_price?: string | null;
  intrabar_status?: RecognitionIntrabarStatus;
  intrabar_note?: string | null;
  preview_draft: ChartAssetDraft;
  adopt_draft: ChartAssetDraft;
}

export interface RecognitionScanPayload {
  symbol: string;
  timeframe: string;
  scale: RecognitionScale;
  status: RecognitionScanStatus;
  as_of: string | null;
  bars_scanned: number;
  min_bars_required: number;
  items: RecognitionItemResponse[];
}

export async function loadRecognitionScan(
  params: {
    symbol: string;
    timeframe: string;
    scale: RecognitionScale;
  },
  options: { signal?: AbortSignal } = {},
): Promise<RecognitionScanPayload> {
  const query = new URLSearchParams({
    symbol: params.symbol,
    timeframe: params.timeframe,
    scale: params.scale,
  });
  const envelope = await fetchGatewayJson<{ data: RecognitionScanPayload }>(`/api/v1/recognition?${query.toString()}`, {
    signal: options.signal,
  });
  return envelope.data;
}
