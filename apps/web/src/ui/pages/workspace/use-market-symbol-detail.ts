import { useCallback, useEffect, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { isRequestAborted } from "./workspace-controller-utils";
import { loadMarketDetail, type MarketSymbolDetailResponse } from "./market-client";
import type { PendingRequest } from "./workspace-controller-types";

/**
 * 当前交易对的**详情载荷**（现价、徽标、关键位）与它自己那一格错误位。
 *
 * 它从 `use-workspace-market-data` 里分出来，是因为那个文件顶到了 500 行预算、而这一支自成一体：
 * 只依赖 `selectedSymbolId`，与窗口/历史/实时那半区没有共享状态。
 *
 * **现价仍然只有一个写入口**：两条流（`@ticker` 帧与 `@kline` 帧的收盘价）谁后到谁算，
 * 由调用方经 `applyLivePrice` 写进来——那个入口住在这里，语义没有变。
 */
const DETAIL_HYDRATE_COOLDOWN_MS = 5_000;

export function useMarketSymbolDetail(selectedSymbolId: string) {
  const [detail, setDetail] = useState<MarketSymbolDetailResponse | null>(null);
  const [livePriceFallback, setLivePriceFallback] = useState<{ symbol: string; price: string } | null>(null);
  const [marketError, setMarketError] = useState<ErrorFact | null>(null);
  const detailRef = useRef<MarketSymbolDetailResponse | null>(null);
  detailRef.current = detail;
  const detailRequestRef = useRef<PendingRequest | null>(null);
  const detailRequestSequenceRef = useRef(0);
  const lastAutoHydrateAtRef = useRef(0);

  const refreshDetail = useCallback(
    (replaceInFlight = false) => {
      if (!selectedSymbolId) return;
      const activeRequest = detailRequestRef.current;
      if (activeRequest) {
        if (!replaceInFlight) return;
        activeRequest.controller.abort();
      }
      const controller = new AbortController();
      const sequence = ++detailRequestSequenceRef.current;
      detailRequestRef.current = { controller, sequence };
      void loadMarketDetail(selectedSymbolId, { signal: controller.signal })
        .then((nextDetail) => {
          if (detailRequestRef.current?.sequence !== sequence || nextDetail.symbol !== selectedSymbolId) return;
          setDetail(nextDetail);
          setLivePriceFallback((current) => (current?.symbol === selectedSymbolId ? null : current));
          setMarketError(null);
        })
        .catch((cause) => {
          if (isRequestAborted(cause) || detailRequestRef.current?.sequence !== sequence) return;
          setMarketError({ kind: "key", zh: "当前交易对实时行情暂不可用。" });
        })
        .finally(() => {
          if (detailRequestRef.current?.sequence === sequence) detailRequestRef.current = null;
        });
    },
    [selectedSymbolId],
  );

  /**
   * 收到当前交易对的实时价。若初始 detail 因冷启动受阻为 null，先把流里的现价落到兜底显示位，
   * 并按 5s 节流触发一次单飞 `refreshDetail(false)` 把完整详情水合回来。
   */
  const applyLivePrice = useCallback(
    (symbol: string, price: string) => {
      setDetail((current) =>
        current?.symbol === symbol && current.market.price !== price
          ? { ...current, market: { ...current.market, price } }
          : current,
      );
      if (detailRef.current?.symbol !== symbol) {
        setLivePriceFallback((current) =>
          current?.symbol === symbol && current.price === price ? current : { symbol, price },
        );
        const now = Date.now();
        if (
          symbol === selectedSymbolId &&
          !detailRequestRef.current &&
          now - lastAutoHydrateAtRef.current >= DETAIL_HYDRATE_COOLDOWN_MS
        ) {
          lastAutoHydrateAtRef.current = now;
          refreshDetail(false);
        }
      }
      setMarketError(null);
    },
    [refreshDetail, selectedSymbolId],
  );

  useEffect(() => {
    setDetail(null);
    setLivePriceFallback(null);
    setMarketError(null);
    lastAutoHydrateAtRef.current = 0;
    refreshDetail(true);
    return () => {
      detailRequestRef.current?.controller.abort();
    };
  }, [refreshDetail, selectedSymbolId]);

  const livePrice =
    detail?.symbol === selectedSymbolId
      ? detail.market.price
      : livePriceFallback?.symbol === selectedSymbolId
        ? livePriceFallback.price
        : null;

  return { applyLivePrice, detail, livePrice, marketError, refreshDetail };
}
