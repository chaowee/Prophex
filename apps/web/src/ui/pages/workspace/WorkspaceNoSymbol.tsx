import { Search } from "lucide-react";

import { AnalysisOfflineCard } from "@/ui/domains/analysis/analysis-offline-card";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { MarketSourceState } from "@/ui/lib/market-source-state";
import { Button } from "@/ui/primitives/button/Button";

import { WorkspaceEmptyBody } from "./WorkspaceEmptyBody";
import { WorkspaceResearchDockEmpty } from "./WorkspaceResearchDockEmpty";

interface WorkspaceNoSymbolProps {
  marketSource: MarketSourceState;
  watchlistPending: boolean;
  /** 自选里已读到的条数：区分「读到了、是空的」与「有项但还没选」。 */
  watchlistCount: number;
  onRetryGatewayConnection: () => void | Promise<void>;
  retryInFlight?: boolean;
  /** 中栏动作聚焦左栏搜索框；没有这个句柄就不渲染会点空的按钮。 */
  onFocusSymbolSearch?: () => void;
}

/**
 * 没有选中交易对时的工作台：仍是左栏 + 中栏白卡 + 右栏三列。
 *
 * 行情源的状态在顶部状态条；下方白卡主体只回答“这块区域是什么、现在能做什么”。
 * 右栏保留完整页签与各页签空态，不拉任何按交易对的图表/报告/分析/会话数据。
 * 这里不挂 `WorkspacePage`——那会把一整组按交易对的请求误发出去。
 */
export function WorkspaceNoSymbol({
  marketSource,
  watchlistPending,
  watchlistCount,
  onRetryGatewayConnection,
  retryInFlight = false,
  onFocusSymbolSearch,
}: WorkspaceNoSymbolProps) {
  const t = useT();
  const retry = () => void onRetryGatewayConnection();
  const hasStatus = marketSource.kind !== "ok";
  const searchAction = onFocusSymbolSearch ? (
    <Button variant="quiet" size="dense" leadingIcon={<Search size={13} />} onClick={onFocusSymbolSearch}>
      {t("搜索交易对")}
    </Button>
  ) : null;

  const statusCard = hasStatus ? (
    <div className="workspace-canvas__status-bar">
      {marketSource.kind === "unknown" ? (
        <AnalysisOfflineCard pending detail={marketSource.card.detail} title={marketSource.card.title} />
      ) : marketSource.kind === "unconfirmed" ? (
        <AnalysisOfflineCard
          detail={marketSource.card.detail}
          isRetrying={retryInFlight}
          onRetry={retry}
          title={marketSource.card.title}
        />
      ) : (
        <AnalysisOfflineCard
          cause={marketSource.card.cause}
          causeHint={marketSource.card.hint}
          detail={marketSource.card.detail}
          isRetrying={retryInFlight}
          onRetry={marketSource.card.canRetry ? retry : undefined}
          title={marketSource.card.title}
        />
      )}
    </div>
  ) : null;

  const body = watchlistPending ? (
    <WorkspaceEmptyBody
      icon={<Search size={22} strokeWidth={1.8} />}
      title={t("从左侧选择交易对开始。")}
      detail={t("也可以直接搜索交易对。")}
      actions={searchAction}
    />
  ) : watchlistCount === 0 ? (
    <WorkspaceEmptyBody
      icon={<Search size={22} strokeWidth={1.8} />}
      title={t("搜索并添加第一个交易对")}
      detail={t("添加后，K 线、报告与会话都会按交易对归档。")}
      actions={searchAction}
    />
  ) : (
    <WorkspaceEmptyBody
      icon={<Search size={22} strokeWidth={1.8} />}
      title={t("从左侧选择交易对开始。")}
      detail={t("选一个自选交易对查看 K 线、报告与会话。")}
      actions={searchAction}
    />
  );

  return (
    <div className="workspace-layout">
      <section
        className={`workspace-canvas workspace-canvas--empty${hasStatus ? " workspace-canvas--with-status" : ""}`}
        aria-label={t("工作台主区")}
      >
        {statusCard}
        <div className="workspace-canvas__body">{body}</div>
      </section>
      <WorkspaceResearchDockEmpty />
    </div>
  );
}
