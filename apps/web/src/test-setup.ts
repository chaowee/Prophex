import { beforeEach } from "vitest";

const workerChannels = new Map<string, Set<LocalBroadcastChannel>>();

class LocalBroadcastChannel extends EventTarget {
  readonly name: string;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onmessageerror: ((event: MessageEvent) => void) | null = null;
  private closed = false;

  constructor(name: string) {
    super();
    this.name = String(name);
    let peers = workerChannels.get(this.name);
    if (!peers) {
      peers = new Set();
      workerChannels.set(this.name, peers);
    }
    peers.add(this);
  }

  postMessage(data: unknown): void {
    if (this.closed) return;
    const peers = workerChannels.get(this.name);
    if (!peers) return;
    for (const peer of peers) {
      if (peer === this || peer.closed) continue;
      queueMicrotask(() => {
        if (peer.closed) return;
        const event = new MessageEvent("message", { data });
        peer.onmessage?.(event);
        peer.dispatchEvent(event);
      });
    }
  }

  close(): void {
    this.closed = true;
    workerChannels.get(this.name)?.delete(this);
  }
}

// 隔离 Node worker_threads 级全局 BroadcastChannel，防止并发测试 worker 间串扰界面偏好快照。
Object.defineProperty(globalThis, "BroadcastChannel", {
  configurable: true,
  writable: true,
  value: LocalBroadcastChannel,
});

import { resetUiPreferencesStore } from "@/ui/lib/ui-preferences-store";

beforeEach(() => {
  resetUiPreferencesStore();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("prophex:test-reset"));
    window.localStorage.clear();
  }
});
