import type { RecognitionItem, RecognitionScanResponse } from "@/generated/gateway-response-contracts";
import type { RecognitionScale } from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";

export type RecognitionItemResponse = RecognitionItem;
export type RecognitionScanPayload = RecognitionScanResponse;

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
