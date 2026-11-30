import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import type { MarketSymbolsResponseItem } from "./market-client";

export async function loadWatchlist(options: { signal?: AbortSignal } = {}): Promise<MarketSymbolsResponseItem[]> {
  const response = await fetchGatewayJson<{
    items: MarketSymbolsResponseItem[];
    total: number;
  }>("/api/v1/watchlist", options);
  return response.items;
}

export async function addWatchlistSymbol(symbol: string): Promise<MarketSymbolsResponseItem[]> {
  const response = await fetchGatewayJson<{ items: MarketSymbolsResponseItem[]; total: number }>("/api/v1/watchlist", {
    method: "POST",
    body: JSON.stringify({ symbol }),
  });
  return response.items;
}

export async function removeWatchlistSymbol(symbol: string): Promise<MarketSymbolsResponseItem[]> {
  const response = await fetchGatewayJson<{ items: MarketSymbolsResponseItem[]; total: number }>(
    `/api/v1/watchlist/${encodeURIComponent(symbol)}`,
    {
      method: "DELETE",
    },
  );
  return response.items;
}

/**
 * 整表替换自选顺序。请求的是完整列表，所以同一份顺序重发不会产生第二次效果；
 * 网络把响应弄丢时重试是安全的（`retry` 只给这类有幂等契约的写端点开）。
 */
export async function reorderWatchlistSymbols(symbols: string[]): Promise<MarketSymbolsResponseItem[]> {
  const response = await fetchGatewayJson<{ items: MarketSymbolsResponseItem[]; total: number }>(
    "/api/v1/watchlist/order",
    {
      method: "PUT",
      body: JSON.stringify({ symbols }),
      retry: true,
    },
  );
  return response.items;
}
