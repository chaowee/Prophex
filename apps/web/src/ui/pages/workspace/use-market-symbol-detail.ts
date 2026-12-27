import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { isRequestAborted } from "./workspace-controller-utils";
import { loadMarketDetail, type MarketSymbolDetailResponse } from "@/ui/domains/workspace/market-client";
import type { PendingRequest } from "./workspace-controller-types";

/**
 * 当前交易对的**详情载荷**（徽标、24h 统计与元数据）与解耦的**高频现价外部订阅源**。
 *
 * 实时价帧（`@ticker` 与 `@kline` 收盘价）仅写入轻量 `livePriceStore` 并直接推送至叶子级报价节点，
 * 不再逐帧克隆 `detail` 对象，避免高频行情把整个工作台与研究坞子树反复重渲染。
 */
const DETAIL_HYDRATE_COOLDOWN_MS = 5_000;

export interface LivePriceStore {
  subscribe: (listener: () => void) => () => void;
  getSnapshot: () => string | null;
}

export function useMarketSymbolDetail(selectedSymbolId: string) {
  const [detail, setDetail] = useState<MarketSymbolDetailResponse | null>(null);
  const [marketError, setMarketError] = useState<ErrorFact | null>(null);
  const selectedSymbolRef = useRef(selectedSymbolId);
  selectedSymbolRef.current = selectedSymbolId;
  const detailRef = useRef<MarketSymbolDetailResponse | null>(null);
  detailRef.current = detail;
  const marketErrorRef = useRef<ErrorFact | null>(null);
  marketErrorRef.current = marketError;
  const detailRequestRef = useRef<PendingRequest | null>(null);
  const detailRequestSequenceRef = useRef(0);
  const lastAutoHydrateAtRef = useRef(0);

  const livePriceStateRef = useRef<{ symbol: string; price: string } | null>(null);
  const listenersRef = useRef<Set<() => void>>(new Set());

  const notifyLivePrice = useCallback(() => {
    for (const listener of listenersRef.current) listener();
  }, []);

  const livePriceStore = useMemo<LivePriceStore>(
    () => ({
      subscribe: (listener) => {
        listenersRef.current.add(listener);
        return () => {
          listenersRef.current.delete(listener);
        };
      },
      getSnapshot: () => {
        const current = livePriceStateRef.current;
        return current && current.symbol === selectedSymbolRef.current ? current.price : null;
      },
    }),
    [],
  );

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
          if (
            livePriceStateRef.current?.symbol !== selectedSymbolId &&
            typeof nextDetail.market.price === "string" &&
            nextDetail.market.price.length > 0
          ) {
            livePriceStateRef.current = { symbol: selectedSymbolId, price: nextDetail.market.price };
            notifyLivePrice();
          }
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
    [notifyLivePrice, selectedSymbolId],
  );

  /**
   * 收到当前交易对的实时价。仅更新外部现价存储而不克隆 `detail`；
   * 若初始 detail 因冷启动受阻为 null，按 5s 节流触发一次单飞 `refreshDetail(false)` 水合静态详情。
   */
  const applyLivePrice = useCallback(
    (symbol: string, price: string) => {
      if (symbol === selectedSymbolRef.current) {
        const prev = livePriceStateRef.current;
        if (!prev || prev.symbol !== symbol || prev.price !== price) {
          livePriceStateRef.current = { symbol, price };
          notifyLivePrice();
        }
      }
      if (detailRef.current?.symbol !== symbol) {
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
      if (marketErrorRef.current !== null) {
        setMarketError(null);
      }
    },
    [notifyLivePrice, refreshDetail, selectedSymbolId],
  );

  useEffect(() => {
    livePriceStateRef.current = null;
    notifyLivePrice();
    setDetail(null);
    setMarketError(null);
    lastAutoHydrateAtRef.current = 0;
    refreshDetail(true);
    return () => {
      detailRequestRef.current?.controller.abort();
    };
  }, [notifyLivePrice, refreshDetail, selectedSymbolId]);

  return { applyLivePrice, detail, livePriceStore, marketError, refreshDetail };
}
