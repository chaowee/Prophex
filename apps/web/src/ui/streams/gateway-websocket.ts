import { gatewayWebSocketProtocols } from "@/ui/lib/gateway-client";
import { getGatewayOrigin } from "@/ui/lib/runtime-config";
import { logger } from "@/ui/lib/logger";

/** 打开本机网关的同源 WebSocket；令牌经 Sec-WebSocket-Protocol 传入。 */
export function openGatewayWebSocket<TEvent>(
  path: string,
  label: string,
  onEvent: (event: TEvent) => void,
  onClosed: () => void,
): WebSocket | null {
  const protocols = gatewayWebSocketProtocols();
  if (protocols.length === 0) return null;
  const origin = getGatewayOrigin().replace(/^http/i, "ws");
  const socket = new WebSocket(`${origin}${path}`, protocols);
  socket.addEventListener("message", (event) => {
    const raw = String(event.data);
    try {
      const parsed: unknown = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || !("type" in parsed)) {
        logger.warn(`${label} stream message ignored: no type field`, { bytes: raw.length });
        return;
      }
      onEvent(parsed as TEvent);
    } catch (error) {
      logger.warn(`${label} stream message ignored: unparseable`, {
        bytes: raw.length,
        error: String(error),
      });
    }
  });
  socket.addEventListener("close", onClosed);
  return socket;
}
