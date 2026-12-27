import type { MarketStreamConnectionReason } from "@/generated/gateway-contracts";
import type { PriceAlertItem } from "@/generated/gateway-response-contracts";

/**
 * 行情 WebSocket 的事件形状（网关 `/market/stream` 的契约镜像）。
 *
 * `MarketDataSource` 与 `MarketStreamConnectionReason` 由 `gateway-contracts.ts` 单源生成。
 */
export type MarketStreamEvent =
  | {
      type: "connection";
      status: "connecting" | "connected" | "reconnecting" | "disconnected";
      reason?: MarketStreamConnectionReason;
      event_at?: string;
    }
  | { type: "ticker"; symbol: string; price: string; change_24h: string; event_at: string }
  | {
      type: "kline";
      symbol: string;
      timeframe: string;
      point: {
        ts: string;
        open: string;
        high: string;
        low: string;
        close: string;
        volume: string;
        taker_buy_base_volume?: string | null;
      };
      closed: boolean;
      event_at: string;
    }
  | {
      type: "snapshot";
      tickers: Array<{ type: "ticker"; symbol: string; price: string; change_24h: string; event_at?: string }>;
      klines: Array<Extract<MarketStreamEvent, { type: "kline" }>>;
      connection: "connecting" | "connected" | "reconnecting" | "disconnected";
      event_at: string;
    };

export type AlertStreamStatus = "connecting" | "connected" | "reconnecting" | "auth_failed" | "server_busy";

export type AlertStreamEvent =
  | {
      type: "connection";
      status: "connecting" | "connected" | "reconnecting" | "disconnected";
      reason?: MarketStreamConnectionReason;
      event_at?: string;
    }
  | {
      type: "alert_triggered";
      alert: PriceAlertItem;
      event_at: string;
    };
