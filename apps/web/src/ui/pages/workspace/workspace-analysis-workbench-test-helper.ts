import { vi } from "vitest";

import type { WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { readinessFor } from "./symbol-readiness-test-helper";
import type { SymbolReadiness } from "./symbol-readiness";
import type { TaskResponse } from "./task-client";
import { makePositionGroup } from "./trading-profile-test-fixture";

/** 分析工作台的测试桩：默认行情就绪、任务已确认、本次仓位未启用。 */
export function workbenchProps(overrides: Record<string, unknown> = {}): WorkspaceAnalysisWorkbenchProps {
  const analysisTimeframe = (overrides.analysisTimeframe ?? "1h") as AnalysisTimeframe;
  const task = (overrides.task ?? null) as TaskResponse | null;
  const readiness = (overrides.readiness as SymbolReadiness | undefined) ?? readinessFor({ task, taskConfirmed: true });
  return {
    symbol: "BTCUSDT",
    task,
    readiness,
    taskEvents: [],
    analysisTimeframe,
    reference: undefined,
    // 默认"没读到"没有话说：只有真的失败过才出现那一行。
    referenceError: null,
    onRetryReference: vi.fn(),
    isStarting: false,
    isCancelling: false,
    onAnalysisTimeframeChange: vi.fn(),
    onOpenTechnicalInputs: vi.fn(),
    position: makePositionGroup(),
    onOpenHistory: vi.fn(),
    onClearHistory: vi.fn(),
    onStart: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  };
}
