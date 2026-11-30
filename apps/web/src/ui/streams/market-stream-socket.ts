import { getGatewayOrigin, getLocalToken } from "@/ui/lib/runtime-config";
import { logger } from "@/ui/lib/logger";
import type { MarketStreamEvent } from "@/ui/lib/market-contracts";

/**
 * 行情 WebSocket 的建连与帧解析（令牌经 `Sec-WebSocket-Protocol` 传入，端点）。
 *
 * 实现住在 `ui/streams` 而不是 `pages/workspace`：连接状态机与 Provider 都在这一层，
 * 传输实现与它们同层才不会让 streams 反向依赖 pages；事件形状本身在 `ui/lib/market-contracts`。
 */
export function openMarketStream(onEvent: (event: MarketStreamEvent) => void, onClosed: () => void): WebSocket | null {
  const token = getLocalToken();
  if (!token) return null;
  const origin = getGatewayOrigin().replace(/^http/i, "ws");
  const socket = new WebSocket(`${origin}/api/v1/market/stream`, ["prophex-v1", token]);
  socket.addEventListener("message", (event) => {
    const raw = String(event.data);
    try {
      const parsed: unknown = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || !("type" in parsed)) {
        // 丢一条 = 图上那根或自选价停住不动，直到下一条才看得出来——所以要留一句。
        // 不记正文：载荷是行情，且长度无上界。
        logger.warn("market stream message ignored: no type field", { bytes: raw.length });
        return;
      }
      onEvent(parsed as MarketStreamEvent);
    } catch (error) {
      logger.warn("market stream message ignored: unparseable", {
        bytes: raw.length,
        error: String(error),
      });
    }
  });
  socket.addEventListener("close", onClosed);
  return socket;
}
