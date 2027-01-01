import { logger } from "@/ui/lib/logger";

import { saveUiPreference, type UiPreferenceKey } from "./ui-preferences-client";
import {
  clearUiPreferenceDirty,
  dirtyUiPreferenceKeys,
  markUiPreferenceDirty,
  readUiPreferenceRaw,
  uiPreferencesLoadState,
  writeUiPreferenceRaw,
} from "./ui-preferences-store";

const saveQueues = new Map<string, Promise<void>>();

function enqueueSave(key: UiPreferenceKey, payload: unknown, revision: number): Promise<void> {
  const previous = saveQueues.get(key) ?? Promise.resolve();
  const next = previous
    .then(() => saveUiPreference(key, payload))
    .then(() => clearUiPreferenceDirty(key, revision))
    .catch((error: unknown) => {
      logger.warn("ui preference save failed", { key, error: String(error) });
    });
  saveQueues.set(key, next);
  void next.finally(() => {
    if (saveQueues.get(key) === next) saveQueues.delete(key);
  });
  return next;
}

/**
 * 写一份界面偏好：先更新进程内快照，再按键串行写网关，并返回本次落库队列 Promise。
 *
 * 默认仅在 `ready` 状态下落库：`pending` 与 `degraded` 下的自动回显只改内存、不覆盖服务器真值；
 * 若调用方明确传入 `userInitiated: true`（用户主动交互改动），则即使尚未 `ready` 也会标脏，
 * 既不被稍后落地的服务器快照冲掉，也会在 `ready` 建立后自动补刷落库。
 */
export function writeUiPreference(
  key: UiPreferenceKey,
  payload: unknown,
  options?: { userInitiated?: boolean },
): Promise<void> {
  writeUiPreferenceRaw(key, payload);
  if (uiPreferencesLoadState() !== "ready") {
    if (options?.userInitiated) {
      markUiPreferenceDirty(key);
    }
    return Promise.resolve();
  }
  const revision = markUiPreferenceDirty(key);
  return enqueueSave(key, payload, revision);
}

/** 连接恢复并完成快照对齐后，将 `pending`/`degraded` 期间用户主动产生的脏键串行刷回网关。 */
export function flushDirtyUiPreferences(): void {
  if (uiPreferencesLoadState() !== "ready") return;
  for (const key of dirtyUiPreferenceKeys()) {
    const payload = readUiPreferenceRaw(key);
    if (payload === undefined) continue;
    const revision = markUiPreferenceDirty(key);
    enqueueSave(key as UiPreferenceKey, payload, revision);
  }
}
