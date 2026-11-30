import { useRef, useSyncExternalStore } from "react";

/**
 * 界面偏好的进程内响应式快照。
 *
 * 网关 SQLite 是唯一持久化来源；组件经 `useUiPreference`（`useSyncExternalStore`）订阅快照，
 * 启动读取落地或跨标签页同步时自动刷新，而挂载阶段绝不反向触发冗余 PUT。
 */
type UiPreferencesSnapshot = Record<string, unknown>;

/**
 * 偏好快照的服务器同步状态：
 * - `pending`：还没拿到服务器答案（初始化未完成）；
 * - `ready`：服务器快照已应用——此后写才是"用户改动"，可以落库；
 * - `degraded`：本轮读失败，快照是默认兜底——此时的一切写都只留在内存，
 *   否则兜底值会 PUT 回去覆盖服务器真值；degraded 期间心跳重读直到 ready。
 */
type UiPreferencesLoadState = "pending" | "ready" | "degraded";

const CHANNEL_NAME = "prophex:ui-preferences";

let snapshot: UiPreferencesSnapshot = {};
let loadState: UiPreferencesLoadState = "pending";
const writeRevisions = new Map<string, number>();
const ackedRevisions = new Map<string, number>();
const listeners = new Set<() => void>();
let broadcastChannel: BroadcastChannel | null | undefined;

function notifyListeners(): void {
  for (const listener of listeners) {
    listener();
  }
}

function getBroadcastChannel(): BroadcastChannel | null {
  if (broadcastChannel !== undefined) return broadcastChannel;
  if (typeof BroadcastChannel === "undefined") {
    broadcastChannel = null;
    return null;
  }
  try {
    const channel = new BroadcastChannel(CHANNEL_NAME);
    channel.onmessage = (event: MessageEvent<{ key?: unknown; payload?: unknown }>) => {
      const data = event.data;
      if (data && typeof data === "object" && typeof data.key === "string") {
        snapshot = { ...snapshot, [data.key]: data.payload };
        notifyListeners();
      }
    };
    broadcastChannel = channel;
  } catch {
    broadcastChannel = null;
  }
  return broadcastChannel;
}

function subscribeUiPreferences(listener: () => void): () => void {
  getBroadcastChannel();
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function isUiPreferenceDirty(key: string): boolean {
  return (writeRevisions.get(key) ?? 0) > (ackedRevisions.get(key) ?? 0);
}

export function resetUiPreferencesStore(): void {
  snapshot = {};
  loadState = "pending";
  writeRevisions.clear();
  ackedRevisions.clear();
  notifyListeners();
}

export function uiPreferencesLoadState(): UiPreferencesLoadState {
  return loadState;
}

export function markUiPreferencesReady(): void {
  loadState = "ready";
}

export function markUiPreferencesDegraded(): void {
  loadState = "degraded";
}

export function applyUiPreferencesSnapshot(next: UiPreferencesSnapshot): void {
  getBroadcastChannel();
  const preserved: UiPreferencesSnapshot = {};
  for (const key of writeRevisions.keys()) {
    if (isUiPreferenceDirty(key) && key in snapshot) {
      preserved[key] = snapshot[key];
    }
  }
  snapshot = { ...next, ...preserved };
  notifyListeners();
}

export function readUiPreferenceRaw(key: string): unknown {
  return key in snapshot ? snapshot[key] : undefined;
}

export function writeUiPreferenceRaw(key: string, payload: unknown, options?: { broadcast?: boolean }): void {
  snapshot = { ...snapshot, [key]: payload };
  notifyListeners();
  if (options?.broadcast !== false) {
    try {
      getBroadcastChannel()?.postMessage({ key, payload });
    } catch {
      // 跨标签页通知失败不影响当前页面的状态与网关持久化。
    }
  }
}

export function markUiPreferenceDirty(key: string): number {
  const nextRevision = (writeRevisions.get(key) ?? 0) + 1;
  writeRevisions.set(key, nextRevision);
  return nextRevision;
}

export function clearUiPreferenceDirty(key: string, revision?: number): void {
  const latest = writeRevisions.get(key) ?? 0;
  if (revision === undefined || latest <= revision) {
    ackedRevisions.set(key, latest);
  }
}

export function dirtyUiPreferenceKeys(): string[] {
  const keys: string[] = [];
  for (const key of writeRevisions.keys()) {
    if (isUiPreferenceDirty(key) && key in snapshot) {
      keys.push(key);
    }
  }
  return keys;
}

const UNINITIALIZED = Symbol("uninitialized");

/** 订阅单个界面偏好键，对同一原始引用缓存解析结果以满足 useSyncExternalStore 引用稳定性。 */
export function useUiPreference<T>(key: string, resolve: (raw: unknown) => T): T {
  const cacheRef = useRef<{ raw: unknown; value: T }>({ raw: UNINITIALIZED, value: undefined as unknown as T });
  const resolveRef = useRef(resolve);
  resolveRef.current = resolve;

  return useSyncExternalStore(
    subscribeUiPreferences,
    () => {
      const currentRaw = readUiPreferenceRaw(key);
      if (Object.is(cacheRef.current.raw, currentRaw)) {
        return cacheRef.current.value;
      }
      const nextValue = resolveRef.current(currentRaw);
      cacheRef.current = { raw: currentRaw, value: nextValue };
      return nextValue;
    },
    () => resolveRef.current(undefined),
  );
}
