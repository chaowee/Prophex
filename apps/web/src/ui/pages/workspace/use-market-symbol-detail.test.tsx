import { act, render, screen, waitFor } from "@testing-library/react";
import { useSyncExternalStore } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as marketClient from "@/ui/domains/workspace/market-client";
import { useMarketSymbolDetail, type LivePriceStore } from "./use-market-symbol-detail";

function LivePriceLeaf({ store, fallback }: { store: LivePriceStore; fallback: string | null }) {
  const price = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return <span data-testid="leaf-price">{price ?? fallback ?? "--"}</span>;
}

describe("useMarketSymbolDetail livePrice decoupling", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("streams livePrice ticks to leaf subscribers without cloning detail or re-rendering parent", async () => {
    const detailResponse = {
      symbol: "BTCUSDT",
      market_available: true,
      data_source: "live" as const,
      market: {
        price: "68000",
        change_24h_percent: "1.5",
        volume_24h: "1000",
        quote_volume_24h: "68000000",
      },
      levels: [],
    };
    vi.spyOn(marketClient, "loadMarketDetail").mockResolvedValue(detailResponse as never);

    let parentRenders = 0;
    const seenDetails: unknown[] = [];
    let pushTick: ((symbol: string, price: string) => void) | null = null;

    function Host() {
      parentRenders += 1;
      const { applyLivePrice, detail, livePriceStore } = useMarketSymbolDetail("BTCUSDT");
      pushTick = applyLivePrice;
      if (detail) seenDetails.push(detail);
      return <LivePriceLeaf fallback={detail?.market.price ?? null} store={livePriceStore} />;
    }

    render(<Host />);
    await waitFor(() => expect(screen.getByTestId("leaf-price").textContent).toBe("68000"));

    const rendersAfterHydrate = parentRenders;
    const detailRefAfterHydrate = seenDetails.at(-1);

    act(() => {
      pushTick?.("BTCUSDT", "68100");
      pushTick?.("BTCUSDT", "68250");
      pushTick?.("BTCUSDT", "68400");
    });

    expect(screen.getByTestId("leaf-price").textContent).toBe("68400");
    expect(parentRenders).toBe(rendersAfterHydrate);
    expect(seenDetails.at(-1)).toBe(detailRefAfterHydrate);
  });
});
