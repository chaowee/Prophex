import { useSyncExternalStore } from "react";

import type {
  AnalysisTimeframe,
  PriceAlertCondition,
  PriceAlertSourceKind,
  PriceAlertStatus,
  PriceAlertTriggerMode,
} from "@/generated/gateway-contracts";
import type { PriceAlertCreatePayload } from "@/generated/gateway-request-contracts";
import { notifyDesktopStateChanged } from "@/ui/lib/desktop-bridge";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { buildQuery } from "@/ui/lib/query-utils";

export interface PriceAlertItem {
  alert_id: string;
  symbol: string;
  timeframe: AnalysisTimeframe;
  source_kind: PriceAlertSourceKind;
  asset_id?: string | null;
  report_id?: string | null;
  plan_id?: string | null;
  target_role?: string | null;
  label: string;
  trigger_mode: PriceAlertTriggerMode;
  condition: PriceAlertCondition;
  price_low: string;
  price_high: string;
  status: PriceAlertStatus;
  acknowledged: boolean;
  last_seen_price?: string | null;
  triggered_price?: string | null;
  triggered_at?: string | null;
  created_at: string;
  updated_at: string;
}

type Listener = () => void;
type TriggerListener = (item: PriceAlertItem) => void;

let alertsSnapshot: readonly PriceAlertItem[] = [];
const listeners = new Set<Listener>();
const triggerListeners = new Set<TriggerListener>();
const openPopoverListeners = new Set<Listener>();

export function requestOpenChartAlertsPopover(): void {
  for (const listener of openPopoverListeners) listener();
}

export function subscribeOpenChartAlertsPopover(listener: Listener): () => void {
  openPopoverListeners.add(listener);
  return () => openPopoverListeners.delete(listener);
}

function emitAlertsChange(): void {
  for (const listener of listeners) listener();
}

export function notifyLiveAlertTriggered(item: PriceAlertItem): void {
  upsertPriceAlertInStore(item);
  for (const listener of triggerListeners) listener(item);
}

export function subscribeLiveAlertTriggered(listener: TriggerListener): () => void {
  triggerListeners.add(listener);
  return () => triggerListeners.delete(listener);
}

function subscribeAlerts(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getPriceAlertsSnapshot(): readonly PriceAlertItem[] {
  return alertsSnapshot;
}

export function setPriceAlertsInStore(items: PriceAlertItem[]): void {
  alertsSnapshot = [...items];
  emitAlertsChange();
}

export function upsertPriceAlertInStore(item: PriceAlertItem): void {
  const index = alertsSnapshot.findIndex((entry) => entry.alert_id === item.alert_id);
  if (index >= 0) {
    const next = [...alertsSnapshot];
    next[index] = item;
    alertsSnapshot = next;
  } else {
    alertsSnapshot = [item, ...alertsSnapshot];
  }
  emitAlertsChange();
}

export function removePriceAlertFromStore(alertId: string): void {
  const next = alertsSnapshot.filter((entry) => entry.alert_id !== alertId);
  if (next.length !== alertsSnapshot.length) {
    alertsSnapshot = next;
    emitAlertsChange();
  }
}

export function removeAlertsByAssetIdsInStore(assetIds: Iterable<string>): void {
  const idSet = new Set(assetIds);
  if (idSet.size === 0) return;
  const next = alertsSnapshot.filter((entry) => !entry.asset_id || !idSet.has(entry.asset_id));
  if (next.length !== alertsSnapshot.length) {
    alertsSnapshot = next;
    emitAlertsChange();
  }
}

export function removeAlertsByReportIdInStore(reportId: string): void {
  if (!reportId) return;
  const next = alertsSnapshot.filter((entry) => entry.report_id !== reportId);
  if (next.length !== alertsSnapshot.length) {
    alertsSnapshot = next;
    emitAlertsChange();
  }
}

export function resetPriceAlertsStoreForTests(): void {
  alertsSnapshot = [];
  emitAlertsChange();
}

export function usePriceAlerts(): readonly PriceAlertItem[] {
  return useSyncExternalStore(subscribeAlerts, getPriceAlertsSnapshot, getPriceAlertsSnapshot);
}

export async function loadPriceAlerts(symbol?: string): Promise<PriceAlertItem[]> {
  const response = await fetchGatewayJson<{ items: PriceAlertItem[]; total: number }>(
    `/api/v1/alerts${buildQuery(symbol ? { symbol } : {})}`,
  );
  if (!symbol) {
    setPriceAlertsInStore(response.items);
  }
  return response.items;
}

export async function createPriceAlert(payload: PriceAlertCreatePayload): Promise<PriceAlertItem> {
  const response = await fetchGatewayJson<{ data: PriceAlertItem }>("/api/v1/alerts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  upsertPriceAlertInStore(response.data);
  notifyDesktopStateChanged();
  return response.data;
}

export async function rearmPriceAlert(alertId: string): Promise<PriceAlertItem> {
  const response = await fetchGatewayJson<{ data: PriceAlertItem }>(
    `/api/v1/alerts/${encodeURIComponent(alertId)}/rearm`,
    { method: "POST" },
  );
  upsertPriceAlertInStore(response.data);
  notifyDesktopStateChanged();
  return response.data;
}

export async function acknowledgePriceAlert(alertId: string): Promise<PriceAlertItem> {
  const response = await fetchGatewayJson<{ data: PriceAlertItem }>(
    `/api/v1/alerts/${encodeURIComponent(alertId)}/acknowledge`,
    { method: "POST" },
  );
  upsertPriceAlertInStore(response.data);
  notifyDesktopStateChanged();
  return response.data;
}

export async function acknowledgeAllPriceAlerts(symbol?: string): Promise<number> {
  const response = await fetchGatewayJson<{ data: { acknowledged_count: number } }>(
    `/api/v1/alerts/acknowledge-all${buildQuery(symbol ? { symbol } : {})}`,
    { method: "POST" },
  );
  alertsSnapshot = alertsSnapshot.map((item) =>
    (!symbol || item.symbol === symbol) && (item.status === "triggered" || item.status === "triggered_offline")
      ? { ...item, acknowledged: true }
      : item,
  );
  emitAlertsChange();
  notifyDesktopStateChanged();
  return response.data.acknowledged_count;
}

export async function deletePriceAlert(alertId: string): Promise<boolean> {
  const response = await fetchGatewayJson<{ data: boolean }>(`/api/v1/alerts/${encodeURIComponent(alertId)}`, {
    method: "DELETE",
  });
  removePriceAlertFromStore(alertId);
  notifyDesktopStateChanged();
  return response.data;
}
