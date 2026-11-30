import { logger } from "@/ui/lib/logger";

import { loadUiPreferences } from "./ui-preferences-client";
import { flushDirtyUiPreferences } from "./ui-preferences";
import { applyUiPreferencesSnapshot, markUiPreferencesDegraded, markUiPreferencesReady } from "./ui-preferences-store";

let inFlight: Promise<void> | null = null;

/**
 * 启动时把网关里的界面偏好读进内存快照。
 *
 * 读不到网关时不让整个工作台停摆：本次运行使用内存默认值，状态标为 `degraded`——
 * 心跳会一轮轮重读直到拿到服务器答案，在此之前的一切偏好写都只留在内存，
 * 兜底值不会反写覆盖服务器。
 */
export function initializeUiPreferences(): Promise<void> {
  // 首次同步与重试可能同时到达；共享同一轮读取，避免旧快照晚到覆盖新快照。
  if (inFlight !== null) return inFlight;
  inFlight = loadAndApply().finally(() => {
    inFlight = null;
  });
  return inFlight;
}

async function loadAndApply(): Promise<void> {
  try {
    const snapshot = await loadUiPreferences();
    applyUiPreferencesSnapshot(snapshot);
    markUiPreferencesReady();
    flushDirtyUiPreferences();
  } catch (error) {
    logger.warn("ui preferences load failed; keeping memory defaults", { error: String(error) });
    markUiPreferencesDegraded();
  }
}
