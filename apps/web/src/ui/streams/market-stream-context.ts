import { createContext, useContext } from "react";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";

/**
 * 实时流这一侧的连接状态。
 *
 * `disconnected` 说的是"**试过，没连着**"，不是"还没探测过"——后者由 `connecting` 表达
 * （transport 与镜像它的那格初值都是它）。没连着的时候图上那份由 REST 兜底轮询供着，
 * 所以"REST 补洞"这句撑得住；但它说的是**供数通路**，不是数据新鲜度（那看 `resolveMarketFreshness`）。
 */
export type StreamStatus =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "disconnected"
  | "auth_failed"
  | "stream_full"
  | "rejected";
export type ChartSubscription = { symbol: string; timeframe: string; onEvent: (event: MarketStreamEvent) => void };

type ConnectionEvent = Extract<MarketStreamEvent, { type: "connection" }>;

/**
 * 一条 connection 事件对应界面上的哪种状态：带 `reason` 的那些比 `status` 更具体。
 *
 * `disconnected` 只说"断了"，而 reason 说的是"网关主动拒绝、并给了理由"。两个消费方（transport
 * 与工作台的数据 hook）都从这里换算—— 那条被丢掉的事件，就是因为同一句话在两处各解释一遍、
 * 而其中一处谁都不认识它。
 *
 * **三个 reason 各有一个出口**：`invalid_subscription`（网关不收这份订阅载荷）落到
 * 裸 `disconnected`，界面只能说「REST 补洞」，而真相是"网关拒了你的订阅"——`gate:contract` * 逐条钉住"网关会发的每一个 reason 在这里都有专属状态"。
 */
export function streamStatusForConnection(event: ConnectionEvent): StreamStatus {
  if (event.reason === "auth_failed") return "auth_failed";
  if (event.reason === "server_busy") return "stream_full";
  if (event.reason === "invalid_subscription") return "rejected";
  return event.status;
}

interface MarketStreamContextValue {
  status: StreamStatus;
  subscribeChart: (subscription: ChartSubscription) => () => void;
  /** 重发当前订阅：订阅被网关拒绝时的那条出路。 */
  resubscribe: () => void;
}

/**
 * 没有 Provider 时的替身。**注意它不诚实**：`disconnected` 按上面的口径仍然是一句关于**这条流**的话，
 * 而这里连流都没有——事实是"这一层没挂上"；`subscribeChart` 静默返回空操作同样会把订阅丢掉还不报错。
 * 让它改成"未挂载就抛错"是同批 `useTaskStatus` 的口径，但那要先给三个测试文件
 * （`WorkspacePage.test.tsx` / `WorkspacePage.offline.test.tsx` / `useWorkspaceController.test.tsx`，
 * 共 35 条用例直接裸渲染）补一个 Provider 替身——那是测试架构决定，留给用户定。
 */
const fallbackValue: MarketStreamContextValue = {
  status: "disconnected",
  subscribeChart: () => () => undefined,
  resubscribe: () => undefined,
};

export const MarketStreamContext = createContext<MarketStreamContextValue>(fallbackValue);

export function useMarketStream() {
  const value = useContext(MarketStreamContext);
  return value;
}
