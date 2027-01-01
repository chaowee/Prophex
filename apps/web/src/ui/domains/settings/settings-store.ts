import { useSyncExternalStore } from "react";

import type { SettingsData } from "@/generated/gateway-response-contracts";
import { logger } from "@/ui/lib/logger";

const SETTINGS_CHANNEL_NAME = "prophex:settings";

type Listener = () => void;

let currentSnapshot: SettingsData | null = null;
let snapshotExpiresAt = 0;
let listenersBound = false;
let broadcastChannel: BroadcastChannel | null | undefined;
const listeners = new Set<Listener>();

function emitListeners(): void {
  for (const listener of listeners) {
    listener();
  }
}

function getBroadcastChannel(): BroadcastChannel | null {
  if (broadcastChannel !== undefined) return broadcastChannel;
  if (typeof BroadcastChannel === "undefined" || typeof window === "undefined") {
    broadcastChannel = null;
    return null;
  }
  try {
    const channel = new BroadcastChannel(SETTINGS_CHANNEL_NAME);
    channel.onmessage = (event: MessageEvent<{ type?: unknown; settings?: unknown }>) => {
      if (event.data?.type === "settings-updated" && isSettingsSnapshot(event.data.settings)) {
        publishSettingsSnapshot(event.data.settings, { broadcast: false, dispatchWindowEvent: true });
      }
    };
    broadcastChannel = channel;
  } catch {
    broadcastChannel = null;
  }
  return broadcastChannel;
}

function isSettingsSnapshot(value: unknown): value is SettingsData {
  return typeof value === "object" && value !== null && "system" in value && "model" in value;
}

export function ensureSettingsStoreBound(): void {
  if (listenersBound || typeof window === "undefined") return;
  listenersBound = true;
  getBroadcastChannel();
  window.addEventListener("prophex:test-reset", resetSettingsStore);
  window.addEventListener("prophex:settings-updated", (event: Event) => {
    const detail = (event as CustomEvent<unknown>).detail;
    if (isSettingsSnapshot(detail) && detail !== currentSnapshot) {
      currentSnapshot = detail;
      emitListeners();
    }
  });
}

export function resetSettingsStore(): void {
  currentSnapshot = null;
  snapshotExpiresAt = 0;
  emitListeners();
}

export function getSettingsSnapshot(): SettingsData | null {
  ensureSettingsStoreBound();
  return currentSnapshot;
}

export function getFreshSettingsSnapshot(now = Date.now()): SettingsData | null {
  ensureSettingsStoreBound();
  if (currentSnapshot !== null && now < snapshotExpiresAt) {
    return currentSnapshot;
  }
  return null;
}

export function expireSettingsSnapshotFreshness(): void {
  snapshotExpiresAt = 0;
}

/**
 * 将完整设置快照直接写入响应式存储：
 * - 立即通知同页所有 `useSettingsSnapshot` 订阅方（零重复 GET）；
 * - 可选通过 `BroadcastChannel` 携带完整快照同步至同源标签页；
 * - 同步派发 `prophex:settings-updated`（兼容低层 `UiLanguageProvider` 与桌面桥）。
 */
export function publishSettingsSnapshot(
  next: SettingsData,
  options?: { ttlMs?: number; broadcast?: boolean; dispatchWindowEvent?: boolean },
): void {
  ensureSettingsStoreBound();
  const { ttlMs = 1_500, broadcast = true, dispatchWindowEvent = false } = options ?? {};
  currentSnapshot = next;
  snapshotExpiresAt = Date.now() + ttlMs;
  emitListeners();
  if (broadcast) {
    try {
      getBroadcastChannel()?.postMessage({ type: "settings-updated", settings: next });
    } catch (error: unknown) {
      logger.debug("broadcast settings snapshot failed", { error: String(error) });
    }
  }
  if (dispatchWindowEvent && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: next }));
  }
}

export function subscribeSettingsSnapshot(listener: Listener): () => void {
  ensureSettingsStoreBound();
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useSettingsSnapshot(): SettingsData | null {
  return useSyncExternalStore(subscribeSettingsSnapshot, getSettingsSnapshot, getSettingsSnapshot);
}
