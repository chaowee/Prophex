import { useCallback, useRef } from "react";

import type { AnalysisTimeframe, ChartAssetKind } from "@/generated/gateway-contracts";
import type { KLineData } from "klinecharts";
import { createPriceAlert, deletePriceAlert, usePriceAlerts } from "@/ui/lib/alerts-client";
import { gatewayErrorFact, keyFact, type MessageFact } from "@/ui/lib/gateway-client";

import { computeAnchoredVwapSeries } from "./chart-anchored-vwap-overlay";
import { chartToolLabel } from "./chart-labels";
import { formatAnchorPrice } from "./chart-panel-runtime";
import type { ChartAsset } from "./chart-types";
import { parseTimeframeMs } from "./chart-utils";

const ALERTABLE_KINDS: ReadonlySet<ChartAssetKind> = new Set(["horizontal_line", "rectangle", "anchored_vwap"]);

export function isAlertableAsset(asset: Pick<ChartAsset, "kind">): boolean {
  return ALERTABLE_KINDS.has(asset.kind);
}

export function useSelectedAssetAlert({
  selectedAsset,
  symbol,
  timeframe,
  klineData,
  dataPricePrecision,
  setNotice,
}: {
  selectedAsset: ChartAsset | null;
  symbol: string;
  timeframe: string;
  klineData: ReadonlyArray<KLineData>;
  dataPricePrecision?: number;
  setNotice: (fact: MessageFact | null) => void;
}) {
  const allAlerts = usePriceAlerts();
  const busyRef = useRef(false);
  const activeAssetAlert = selectedAsset
    ? allAlerts.find(
        (item) =>
          item.source_kind === "canvas_asset" && item.asset_id === selectedAsset.asset_id && item.status === "armed",
      )
    : undefined;

  const toggleSelectedAssetAlert = useCallback(() => {
    if (!selectedAsset || busyRef.current) return;
    if (activeAssetAlert) {
      busyRef.current = true;
      void deletePriceAlert(activeAssetAlert.alert_id)
        .then(() => {
          setNotice(keyFact("已取消图层触价提醒"));
        })
        .catch((error: unknown) => {
          setNotice(gatewayErrorFact(error, "触价提醒"));
        })
        .finally(() => {
          busyRef.current = false;
        });
      return;
    }
    let priceLow: string | null = null;
    let priceHigh: string | null = null;
    let condition: "cross_any" | "enter_zone" = "cross_any";
    let targetRole: string = selectedAsset.kind;
    if (selectedAsset.kind === "horizontal_line") {
      priceLow = selectedAsset.anchors[0]?.price ?? null;
      priceHigh = priceLow;
    } else if (selectedAsset.kind === "rectangle") {
      const p0 = Number(selectedAsset.anchors[0]?.price ?? "");
      const p1 = Number(selectedAsset.anchors[1]?.price ?? "");
      if (Number.isFinite(p0) && Number.isFinite(p1) && p0 > 0 && p1 > 0) {
        priceLow = formatAnchorPrice(Math.min(p0, p1), dataPricePrecision);
        priceHigh = formatAnchorPrice(Math.max(p0, p1), dataPricePrecision);
        condition = "enter_zone";
      }
    } else if (selectedAsset.kind === "anchored_vwap") {
      const anchorTs = selectedAsset.anchors[0]?.time ? Date.parse(selectedAsset.anchors[0].time) : Number.NaN;
      const series = computeAnchoredVwapSeries(klineData, anchorTs, parseTimeframeMs(timeframe));
      const latest = series.at(-1);
      if (latest && Number.isFinite(latest.vwap) && latest.vwap > 0) {
        priceLow = formatAnchorPrice(latest.vwap, dataPricePrecision);
        priceHigh = priceLow;
        targetRole = "anchored_vwap";
      }
    }
    if (!priceLow) {
      setNotice(keyFact("当前图层在可见窗口内尚无有效价位，无法设防提醒。"));
      return;
    }
    const label = selectedAsset.note?.trim()
      ? `${chartToolLabel(selectedAsset.kind)} · ${selectedAsset.note.trim().slice(0, 24)}`
      : chartToolLabel(selectedAsset.kind);
    busyRef.current = true;
    void createPriceAlert({
      symbol,
      timeframe: timeframe as AnalysisTimeframe,
      source_kind: "canvas_asset",
      asset_id: selectedAsset.asset_id,
      target_role: targetRole,
      label,
      trigger_mode: "touch",
      condition,
      price_low: priceLow,
      price_high: priceHigh,
    })
      .then(() => {
        setNotice(keyFact("已设防图层触价提醒"));
      })
      .catch((error: unknown) => {
        setNotice(gatewayErrorFact(error, "触价提醒"));
      })
      .finally(() => {
        busyRef.current = false;
      });
  }, [activeAssetAlert, dataPricePrecision, klineData, selectedAsset, setNotice, symbol, timeframe]);

  return {
    selectedAssetAlertArmed: Boolean(activeAssetAlert),
    toggleSelectedAssetAlert,
  };
}
