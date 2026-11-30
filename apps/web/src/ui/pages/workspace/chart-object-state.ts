import type { ErrorFact } from "@/ui/lib/gateway-client";
import { zhKey } from "@/ui/lib/i18n/ui-language";

export interface ChartAssetSession {
  generation: number;
  symbol: string;
}

export type ChartAssetCommand = {
  redo: () => void;
  undo: () => void;
  assetIds?: string[];
};

/** 保存操作类型：用于失败项重放前的对账（create/delete 冲突时丢弃）。 */
export type ChartSaveOperation = "create" | "delete" | "update";

export type QueuedChartSave = {
  id: string;
  session: ChartAssetSession;
  operation: () => Promise<void>;
  keys: string[];
  /** 失败句子的事实表示：重试/展示都按当前界面语言重新组装。 */
  message: ErrorFact;
  op: ChartSaveOperation;
  onAttempt?: () => void;
  onFailure?: () => void;
  onConflict?: () => void;
};

export class ChartSaveConflictError extends Error {
  constructor() {
    super("Chart object was changed on the server");
    this.name = "ChartSaveConflictError";
  }
}

/** 工具样式偏好在保存队列里的键：写入方与读失败文案方共用一个前缀，别各写一遍。 */
export function preferenceSaveKey(tool: string) {
  return `preference:${tool}`;
}

export function isPreferenceKey(key: string) {
  return key.startsWith("preference:");
}

/**
 * 建议操作在保存队列里的说法。它与图层写入共用同一条队列、同一个 `op="update"`，
 * 但失败句不能叫"更新图层未保存"——那会把人支去画布上找一条并没有变过的线。
 */
export function decisionOperationLabel(keys: readonly string[]): string | null {
  if (keys.length === 0) return null;
  if (keys.every((key) => key.startsWith("suggestion:"))) return zhKey("建议操作");
  return null;
}

function isLatestStateKey(key: string) {
  return isPreferenceKey(key) || key.startsWith("object-update:");
}

export function refreshFailedLatestOperations(
  failedSaves: QueuedChartSave[],
  keys: string[],
  operation: () => Promise<void>,
  onFailure?: () => void,
  onAttempt?: () => void,
) {
  if (!keys.some(isLatestStateKey)) return failedSaves;
  return failedSaves.map((item) =>
    item.keys.some((key) => keys.includes(key) && isLatestStateKey(key))
      ? { ...item, operation, onFailure, onAttempt }
      : item,
  );
}

export function localChartAssetId() {
  return globalThis.crypto?.randomUUID?.() ?? `chart-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
