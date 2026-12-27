import type { AlertStreamEvent } from "@/ui/lib/market-contracts";
import { openGatewayWebSocket } from "./gateway-websocket";

/** 独立提醒事件 WebSocket：只接收提醒触发与行情连接状态，不混入行情帧。 */
export function openAlertStream(onEvent: (event: AlertStreamEvent) => void, onClosed: () => void): WebSocket | null {
  return openGatewayWebSocket("/api/v1/alerts/stream", "alert", onEvent, onClosed);
}
