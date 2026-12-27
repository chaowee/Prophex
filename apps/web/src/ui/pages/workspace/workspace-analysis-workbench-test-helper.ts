import { vi } from "vitest";

import type { WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import type { RuntimeEventResponse, TaskResponse } from "@/ui/domains/workspace/task-client";
import { readinessFor } from "./symbol-readiness-test-helper";
import type { SymbolReadiness } from "./symbol-readiness";
import { makePositionGroup } from "./trading-profile-test-fixture";

/** 分析工作台的测试桩：默认行情就绪、任务已确认、本次仓位未启用。 */
export function workbenchProps(overrides: Record<string, unknown> = {}): WorkspaceAnalysisWorkbenchProps {
  const analysisTimeframe = (overrides.analysisTimeframe ?? "1h") as AnalysisTimeframe;
  const task = (overrides.task ?? null) as TaskResponse | null;
  const readiness = (overrides.readiness as SymbolReadiness | undefined) ?? readinessFor({ task, taskConfirmed: true });
  return {
    task: {
      symbol: (overrides.symbol as string | undefined) ?? "BTCUSDT",
      task,
      readiness,
      marketBlockHint: overrides.marketBlockHint as string | null | undefined,
      taskEvents: (overrides.taskEvents as RuntimeEventResponse[] | undefined) ?? [],
      taskEventsUnavailable: overrides.taskEventsUnavailable as boolean | undefined,
      taskPollNotice: overrides.taskPollNotice as string | null | undefined,
      isStarting: (overrides.isStarting as boolean | undefined) ?? false,
      isCancelling: (overrides.isCancelling as boolean | undefined) ?? false,
      onRetryTaskEvents: overrides.onRetryTaskEvents as (() => void) | undefined,
      onStart: (overrides.onStart as (() => void) | undefined) ?? vi.fn(),
      onCancel: (overrides.onCancel as (() => void) | undefined) ?? vi.fn(),
    },
    analysis: {
      analysisTimeframe,
      reference: overrides.reference as WorkspaceAnalysisWorkbenchProps["analysis"]["reference"],
      // 默认"没读到"没有话说：只有真的失败过才出现那一行。
      referenceError:
        (overrides.referenceError as WorkspaceAnalysisWorkbenchProps["analysis"]["referenceError"]) ?? null,
      onRetryReference: (overrides.onRetryReference as (() => void) | undefined) ?? vi.fn(),
      onAnalysisTimeframeChange:
        (overrides.onAnalysisTimeframeChange as
          | WorkspaceAnalysisWorkbenchProps["analysis"]["onAnalysisTimeframeChange"]
          | undefined) ?? vi.fn(),
      position: (overrides.position as WorkspaceAnalysisWorkbenchProps["analysis"]["position"]) ?? makePositionGroup(),
      onOpenHistory: (overrides.onOpenHistory as (() => void) | undefined) ?? vi.fn(),
      onClearHistory: (overrides.onClearHistory as (() => void) | undefined) ?? vi.fn(),
    },
    indicators: {
      indicatorMode: overrides.indicatorMode as WorkspaceAnalysisWorkbenchProps["indicators"]["indicatorMode"],
      onIndicatorModeChange: overrides.onIndicatorModeChange as
        | WorkspaceAnalysisWorkbenchProps["indicators"]["onIndicatorModeChange"]
        | undefined,
      indicatorPreset: overrides.indicatorPreset as WorkspaceAnalysisWorkbenchProps["indicators"]["indicatorPreset"],
      onIndicatorPresetChange: overrides.onIndicatorPresetChange as
        | WorkspaceAnalysisWorkbenchProps["indicators"]["onIndicatorPresetChange"]
        | undefined,
      customIndicators: overrides.customIndicators as
        | WorkspaceAnalysisWorkbenchProps["indicators"]["customIndicators"]
        | undefined,
      onCustomIndicatorsChange: overrides.onCustomIndicatorsChange as
        | WorkspaceAnalysisWorkbenchProps["indicators"]["onCustomIndicatorsChange"]
        | undefined,
      indicatorInstances: overrides.indicatorInstances as
        | WorkspaceAnalysisWorkbenchProps["indicators"]["indicatorInstances"]
        | undefined,
      onOpenTechnicalInputs: (overrides.onOpenTechnicalInputs as (() => void) | undefined) ?? vi.fn(),
    },
  };
}
