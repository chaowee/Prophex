import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import { openGatewayWebSocket } from "./gateway-websocket";

/**
 * 行情 WebSocket 的建连与帧解析（令牌经 `Sec-WebSocket-Protocol` 传入，端点）。
 *
 * 实现住在 `ui/streams` 而不是 `pages/workspace`：连接状态机与 Provider 都在这一层，
 * 传输实现与它们同层才不会让 streams 反向依赖 pages；事件形状本身在 `ui/lib/market-contracts`。
 */
export function openMarketStream(onEvent: (event: MarketStreamEvent) => void, onClosed: () => void): WebSocket | null {
  return openGatewayWebSocket("/api/v1/market/stream", "market", onEvent, onClosed);
}
