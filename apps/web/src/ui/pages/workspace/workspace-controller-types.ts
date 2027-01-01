import type { ChartIndicatorInstance } from "@/ui/domains/workspace/chart-panel";
import type { TacticalTaskRuntime } from "@/ui/domains/workspace/tactical-task-runtime-contract";

export interface PendingRequest {
  controller: AbortController;
  sequence: number;
}

/** 网关失败的原因：`auth` = 本地 token 不被接受，`unreachable` = 够不着；`null` = 这一轮没有失败结论。 */
export type WorkspaceGatewayFailure = "auth" | "unreachable" | null;

/** 右栏研究区的四段。 */
export type ResearchTab = "analysis" | "recognition" | "report" | "chat";

/** 右栏首屏页签：工作台的主动作是发起分析，不随行情门变化。 */
export const DEFAULT_RESEARCH_TAB: ResearchTab = "analysis";

export interface UseWorkspaceControllerOptions {
  selectedSymbolId: string;
  isActive: boolean;
  /** 壳层战术任务运行时；独立单测缺省时自动创建本地实例。 */
  tacticalRuntime?: TacticalTaskRuntime;
  /** 已启用指标要求的预热根数（由 WorkspacePage 从指标实例推导后下传）。 */
  warmupBars: number;
  /** 当前画布指标实例（用于「跟随图表」模式下冻结可见指标与核对同步）。 */
  indicatorInstances?: readonly ChartIndicatorInstance[];
  /** 网关此刻够不够得着：工作台据此在**恢复可达**时重读设置（只读一次会把"没问到"留成整段会话的结论）。 */
  gatewayFailure?: WorkspaceGatewayFailure;
  /** 诊断层确认行情源实时可用时为 true，用于受阻恢复后触发补洞与来源升档。 */
  marketLive?: boolean;
  /** 诊断层已确认行情源不可用时为 true，避免完全离线期间发周期性补洞请求。 */
  marketUnavailable?: boolean | null;
  /** 缺口弹层与自愈共用的"行情源不可用/降级"事实。 */
  gapSourceUnavailable?: boolean;
}
