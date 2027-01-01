import { memo, type RefObject } from "react";

import type { MessageFact } from "@/ui/lib/gateway-client";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatMarketDiagnosticDetail } from "@/ui/lib/market-diagnostics";
import { formatDiagnosticsCheckLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { InteractiveRow } from "@/ui/primitives/interactive-row";
import { useOptionalTaskStatus } from "@/ui/streams/task-status-context";

import { SETTINGS_SECTIONS, type SettingsSectionId } from "@/ui/lib/settings-sections";
import type { AppMode } from "./app-mode";
import { SidebarRuntime, SidebarWarmupCard, type SidebarMarketDataStatus } from "./app-sidebar-parts";
import { ResearchSidebarSection, type ResearchSidebarProps } from "./app-sidebar-research";
import { SidebarSearch } from "./app-sidebar-search";
import { SidebarSymbolList } from "./app-sidebar-symbol-list";

const UTILITY_ITEMS: Array<{ id: AppMode; label: string }> = [
  { id: "workspace", label: "工作台" },
  { id: "research", label: "研究" },
  { id: "settings", label: "设置" },
];

const MARKET_OWNED_ALERT_KINDS = new Set(["market_live", "market_network", "upstream_stream"]);
const EMPTY_SYMBOL_CANDIDATES: Array<{ symbol: string; inWatchlist: boolean }> = [];
const NOOP_ADD_CANDIDATE = () => undefined;

interface AppSidebarNavigationProps {
  mode: AppMode;
  activeSettingsSection: SettingsSectionId;
  onModeChange: (mode: AppMode) => void;
  onSettingsSectionChange: (section: SettingsSectionId) => void;
}

interface AppSidebarWatchlistProps {
  filteredSymbols: MarketSymbolsResponseItem[];
  isAdding: boolean;
  /** 排序写回在飞：拖动与键盘移动暂停，避免两次整表替换互相覆盖。 */
  isReordering?: boolean;
  /** 中栏的连接门：false = 自选行不显示价格（保留同高空白）。 */
  showQuotes: boolean;
  onAddSymbol: () => void;
  /** 拖动/键盘调整自选顺序（完整新顺序）。缺省时列表不提供排序入口。 */
  onReorderSymbols?: (symbols: string[]) => void;
  onAddCandidate?: (symbol: string) => void;
  symbolCandidates?: Array<{ symbol: string; inWatchlist: boolean }>;
  symbolCandidatesUnavailable?: boolean;
  searchingSymbols?: boolean;
  onRemoveSymbol: (symbol: string) => void;
  onSearchQueryChange: (value: string) => void;
  onSelectSymbol: (symbol: string) => void;
  removingSymbols: Set<string>;
  /** 中栏空态的动作要能聚焦到这把搜索框（搜索交易对 / 切换交易对）。 */
  searchInputRef?: RefObject<HTMLInputElement | null>;
  searchQuery: string;
  selectedSymbolId: string;
  watchlistFeedback: MessageFact | null;
  watchlistPending?: boolean;
}

interface AppSidebarRuntimeProps {
  gatewayConnected: boolean | null;
  gatewayFailureReason?: "auth" | "unreachable" | null;
  providerRuntimeLabel: string;
  runtimeAlert: string | null;
  /** 这条告警属于哪条诊断检查；市场连通类告警统一由顶栏、研究数据源与诊断页签承接，侧栏仅播报系统级异常。 */
  runtimeAlertKind?: string | null;
  marketDataStatus?: SidebarMarketDataStatus;
  onOpenMarketData?: () => void;
}

interface AppSidebarResearchProps {
  researchSidebar?: ResearchSidebarProps;
  researchBusy?: boolean;
  showWarmupCard?: boolean;
  startingQuickWarmup?: boolean;
  onQuickWarmup?: () => void;
  onDismissWarmup?: () => void;
}

interface AppSidebarProps {
  navigation: AppSidebarNavigationProps;
  watchlist: AppSidebarWatchlistProps;
  runtime: AppSidebarRuntimeProps;
  research?: AppSidebarResearchProps;
}

/** 左侧栏：自选搜索/列表、设置菜单、辅助入口与运行状态。外壳只负责把分组 props 交进来。 */
export const AppSidebar = memo(function AppSidebar({ navigation, watchlist, runtime, research = {} }: AppSidebarProps) {
  const t = useT();
  const language = useUiLanguage();
  const { mode, activeSettingsSection, onModeChange, onSettingsSectionChange } = navigation;
  const {
    gatewayConnected,
    gatewayFailureReason = null,
    providerRuntimeLabel,
    runtimeAlert,
    runtimeAlertKind = null,
    marketDataStatus,
    onOpenMarketData,
  } = runtime;
  const {
    researchSidebar,
    researchBusy = false,
    showWarmupCard = false,
    startingQuickWarmup = false,
    onQuickWarmup,
    onDismissWarmup,
  } = research;
  const workspaceTaskStatus = useOptionalTaskStatus();
  const workspaceBusy =
    workspaceTaskStatus === "running" || workspaceTaskStatus === "cancelling" || workspaceTaskStatus === "recovering";
  const runtimeAlertDetail = runtimeAlert
    ? (formatMarketDiagnosticDetail(runtimeAlert, language) ?? runtimeAlert)
    : null;
  const runtimeAlertText =
    runtimeAlertDetail === null
      ? null
      : runtimeAlertKind === null
        ? runtimeAlertDetail
        : t("{label}：{detail}", {
            label: formatDiagnosticsCheckLabel(runtimeAlertKind, language),
            detail: runtimeAlertDetail,
          });

  return (
    <aside className="sidebar" aria-label={t("侧边栏")}>
      <div className="sidebar__brand">
        <div className="sidebar__brand-wordmark">Prophex</div>
      </div>
      <section className={`sidebar__workspace${mode === "settings" || mode === "research" ? " is-hidden" : ""}`}>
        <SidebarSearch
          isAdding={watchlist.isAdding}
          onAddCandidate={watchlist.onAddCandidate ?? NOOP_ADD_CANDIDATE}
          onAddSymbol={watchlist.onAddSymbol}
          onSearchQueryChange={watchlist.onSearchQueryChange}
          searchInputRef={watchlist.searchInputRef}
          searchQuery={watchlist.searchQuery}
          searchingSymbols={watchlist.searchingSymbols ?? false}
          symbolCandidates={watchlist.symbolCandidates ?? EMPTY_SYMBOL_CANDIDATES}
          symbolCandidatesUnavailable={watchlist.symbolCandidatesUnavailable ?? false}
          watchlistFeedback={watchlist.watchlistFeedback}
        />
        <SidebarSymbolList
          filteredSymbols={watchlist.filteredSymbols}
          isAdding={watchlist.isAdding}
          isReordering={watchlist.isReordering ?? false}
          onRemoveSymbol={watchlist.onRemoveSymbol}
          onReorderSymbols={watchlist.onReorderSymbols}
          onSelectSymbol={watchlist.onSelectSymbol}
          removingSymbols={watchlist.removingSymbols}
          searchQuery={watchlist.searchQuery}
          selectedSymbolId={watchlist.selectedSymbolId}
          showQuotes={watchlist.showQuotes}
          watchlistPending={watchlist.watchlistPending ?? false}
        />
      </section>
      <section className={`sidebar__research${mode === "research" ? "" : " is-hidden"}`}>
        {researchSidebar ? (
          <ResearchSidebarSection {...researchSidebar} />
        ) : (
          <ResearchSidebarSection
            documents={[]}
            activeDocId={null}
            activeAnchor={null}
            onNewResearch={() => undefined}
            onSelectDocument={() => undefined}
          />
        )}
      </section>
      <section className={`sidebar__settings${mode === "settings" ? "" : " is-hidden"}`}>
        <div className="sidebar__section">
          <div className="settings-menu" role="group" aria-label={t("设置分组列表")}>
            {SETTINGS_SECTIONS.map((section) => (
              <InteractiveRow
                key={section.id}
                className="settings-menu__item"
                title={t(section.title)}
                selected={activeSettingsSection === section.id}
                onClick={() => onSettingsSectionChange(section.id)}
              />
            ))}
          </div>
        </div>
      </section>
      {showWarmupCard && mode === "workspace" && onQuickWarmup && onDismissWarmup && onOpenMarketData ? (
        <SidebarWarmupCard
          starting={startingQuickWarmup}
          onQuickWarmup={onQuickWarmup}
          onOpenModal={onOpenMarketData}
          onDismiss={onDismissWarmup}
        />
      ) : null}
      <div className="sidebar__utility" role="group" aria-label={t("辅助入口")}>
        {UTILITY_ITEMS.map((item) => {
          const isActive = mode === item.id || (item.id === "workspace" && mode === "report");
          const isBusy = (item.id === "workspace" && workspaceBusy) || (item.id === "research" && researchBusy);
          return (
            <Button
              key={item.id}
              className={`utility-link${isActive ? " is-active" : ""}`}
              variant="ghost"
              size="default"
              aria-current={isActive ? "page" : undefined}
              data-busy={isBusy ? "true" : undefined}
              title={isBusy ? t("{label}（后台运行中）", { label: t(item.label) }) : undefined}
              onClick={() => onModeChange(item.id)}
            >
              {t(item.label)}
              {isBusy ? <span className="utility-link__dot" aria-hidden="true" /> : null}
            </Button>
          );
        })}
      </div>
      <div className="sidebar__runtime" role="status" aria-label={t("运行状态")}>
        <SidebarRuntime
          gatewayConnected={gatewayConnected}
          gatewayFailureReason={gatewayFailureReason}
          modelLabel={providerRuntimeLabel}
          marketData={marketDataStatus}
          onOpenMarketData={onOpenMarketData}
        />
        {runtimeAlertText && !(runtimeAlertKind !== null && MARKET_OWNED_ALERT_KINDS.has(runtimeAlertKind)) ? (
          // 市场连通与上游流告警统一由顶栏、研究数据源与设置诊断页签展示，避免在左侧栏底角截断并顶跳切换器；
          // 数据库、状态目录、迁移等全局系统级失败照常播报。
          <div className="sidebar-empty" role="alert">
            <span title={runtimeAlertText}>{runtimeAlertText}</span>
          </div>
        ) : null}
      </div>
    </aside>
  );
});
