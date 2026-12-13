import { memo, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Plus } from "lucide-react";

import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatMarketDiagnosticDetail } from "@/ui/lib/market-diagnostics";
import { formatDiagnosticsCheckLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { IconButton } from "@/ui/primitives/icon-button";
import { InteractiveRow } from "@/ui/primitives/interactive-row";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import { TextInput } from "@/ui/primitives/text-input";
import { useFlip } from "@/ui/lib/use-flip";

import { SETTINGS_SECTIONS, type SettingsSectionId } from "@/ui/lib/settings-sections";
import type { AppMode } from "./app-mode";
import { SidebarRuntime, SidebarWarmupCard, SymbolCard, type SidebarMarketDataStatus } from "./app-sidebar-parts";
import { ResearchSidebarSection, type ResearchSidebarProps } from "./app-sidebar-research";
import { useWatchlistReorder } from "./use-watchlist-reorder";

const UTILITY_ITEMS: Array<{ id: AppMode; label: string }> = [
  { id: "workspace", label: "工作台" },
  { id: "research", label: "研究" },
  { id: "settings", label: "设置" },
];

const MARKET_OWNED_ALERT_KINDS = new Set(["market_live", "market_network", "upstream_stream"]);
const EMPTY_SYMBOL_CANDIDATES: Array<{ symbol: string; inWatchlist: boolean }> = [];
const NOOP_ADD_CANDIDATE = () => undefined;
const NOOP_REORDER = () => undefined;

interface AppSidebarProps {
  mode: AppMode;
  activeSettingsSection: SettingsSectionId;
  filteredSymbols: MarketSymbolsResponseItem[];
  gatewayConnected: boolean | null;
  gatewayFailureReason?: "auth" | "unreachable" | null;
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
  providerRuntimeLabel: string;
  removingSymbols: Set<string>;
  runtimeAlert: string | null;
  /** 这条告警属于哪条诊断检查；市场连通类告警统一由顶栏、研究数据源与诊断页签承接，侧栏仅播报系统级异常。 */
  runtimeAlertKind?: string | null;
  /** 中栏空态的动作要能聚焦到这把搜索框（搜索交易对 / 切换交易对）。 */
  searchInputRef?: RefObject<HTMLInputElement | null>;
  searchQuery: string;
  selectedSymbolId: string;
  setActiveSettingsSection: (section: SettingsSectionId) => void;
  setMode: (mode: AppMode) => void;
  watchlistFeedback: MessageFact | null;
  watchlistPending?: boolean;
  researchSidebar?: ResearchSidebarProps;
  marketDataStatus?: SidebarMarketDataStatus;
  showWarmupCard?: boolean;
  startingQuickWarmup?: boolean;
  onQuickWarmup?: () => void;
  onDismissWarmup?: () => void;
  onOpenMarketData?: () => void;
}

/** 左侧栏：自选搜索/列表、设置菜单、辅助入口与运行状态。外壳只负责把 props 交进来。 */
export const AppSidebar = memo(function AppSidebar({
  mode,
  activeSettingsSection,
  filteredSymbols,
  gatewayConnected,
  gatewayFailureReason = null,
  isAdding,
  isReordering = false,
  showQuotes,
  onAddSymbol,
  onReorderSymbols,
  onAddCandidate = NOOP_ADD_CANDIDATE,
  symbolCandidates = EMPTY_SYMBOL_CANDIDATES,
  symbolCandidatesUnavailable = false,
  searchingSymbols = false,
  onRemoveSymbol,
  onSearchQueryChange,
  onSelectSymbol,
  providerRuntimeLabel,
  removingSymbols,
  runtimeAlert,
  runtimeAlertKind = null,
  searchInputRef,
  searchQuery,
  selectedSymbolId,
  setActiveSettingsSection,
  setMode,
  watchlistFeedback,
  watchlistPending = false,
  researchSidebar,
  marketDataStatus,
  showWarmupCard = false,
  startingQuickWarmup = false,
  onQuickWarmup,
  onDismissWarmup,
  onOpenMarketData,
}: AppSidebarProps) {
  const t = useT();
  const language = useUiLanguage();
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
  // 列表换位：增删/过滤导致行位置变化时，既有卡以换位弹簧滑到位、新卡从 blur 现形。
  const symbolListRef = useRef<HTMLDivElement | null>(null);
  const searchAreaRef = useRef<HTMLDivElement | null>(null);
  const [dismissedSuggestQuery, setDismissedSuggestQuery] = useState<string | null>(null);
  const hasSuggestionDropdown = symbolCandidates.length > 0 || symbolCandidatesUnavailable || searchingSymbols;
  const showSuggestions = dismissedSuggestQuery !== searchQuery;
  useEffect(() => {
    if (!showSuggestions || !hasSuggestionDropdown) return;
    const handlePointerDown = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target && searchAreaRef.current?.contains(target)) return;
      setDismissedSuggestQuery(searchQuery);
    };
    document.addEventListener("pointerdown", handlePointerDown);
    return () => document.removeEventListener("pointerdown", handlePointerDown);
  }, [hasSuggestionDropdown, searchQuery, showSuggestions]);
  const handleSuggestKeyDown = (event: React.KeyboardEvent<HTMLElement>) => {
    if (event.key === "Escape" && showSuggestions) {
      if (symbolCandidates.length > 0 || symbolCandidatesUnavailable || searchingSymbols) {
        event.preventDefault();
        setDismissedSuggestQuery(searchQuery);
        searchInputRef?.current?.focus();
      }
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const buttons = Array.from(
      searchAreaRef.current?.querySelectorAll<HTMLButtonElement>(".sidebar__suggestions button:not(:disabled)") ?? [],
    );
    if (buttons.length === 0) return;
    event.preventDefault();
    const currentIndex = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "ArrowDown") {
      buttons[currentIndex < 0 ? 0 : (currentIndex + 1) % buttons.length]?.focus();
    } else {
      buttons[currentIndex <= 0 ? buttons.length - 1 : currentIndex - 1]?.focus();
    }
  };
  const filteredSymbolNames = useMemo(() => filteredSymbols.map((item) => item.symbol), [filteredSymbols]);
  const filteredSymbolsKey = useMemo(() => filteredSymbolNames.join(","), [filteredSymbolNames]);
  useFlip(symbolListRef, filteredSymbolsKey, ".symbol-card", (node) => node.dataset.symbol ?? "");
  // 过滤中的列表只是完整列表的一个子序列，拖动它没法表达"隐藏项该留在哪"；增删/排序
  // 在飞时顺序也还不是一个稳定事实。这三种时候不提供排序入口。
  const reorderEnabled =
    onReorderSymbols !== undefined &&
    filteredSymbols.length > 1 &&
    !isAdding &&
    !isReordering &&
    removingSymbols.size === 0 &&
    searchQuery.trim() === "";
  const reorder = useWatchlistReorder({
    symbols: filteredSymbolNames,
    enabled: reorderEnabled,
    onReorder: onReorderSymbols ?? NOOP_REORDER,
  });
  const priceAlerts = usePriceAlerts();
  const alertStateBySymbol = useMemo(() => {
    const map = new Map<string, "triggered" | "armed">();
    for (const item of priceAlerts) {
      if ((item.status === "triggered" || item.status === "triggered_offline") && !item.acknowledged) {
        map.set(item.symbol, "triggered");
      } else if (item.status === "armed" && !map.has(item.symbol)) {
        map.set(item.symbol, "armed");
      }
    }
    return map;
  }, [priceAlerts]);
  return (
    <aside className="sidebar" aria-label={t("侧边栏")}>
      <div className="sidebar__brand">
        <div className="sidebar__brand-wordmark">Prophex</div>
      </div>
      <section className={`sidebar__workspace${mode === "settings" || mode === "research" ? " is-hidden" : ""}`}>
        <div ref={searchAreaRef} className="sidebar__search-area">
          <form
            className="sidebar__search"
            onSubmit={(event) => {
              event.preventDefault();
              void onAddSymbol();
            }}
          >
            <TextInput
              ref={searchInputRef}
              type="text"
              size="dense"
              autoComplete="off"
              aria-label={t("搜索交易对")}
              placeholder={t("搜索交易对")}
              value={searchQuery}
              onKeyDown={handleSuggestKeyDown}
              onChange={(event) => {
                setDismissedSuggestQuery(null);
                onSearchQueryChange(event.target.value);
              }}
            />
            <IconButton
              type="submit"
              icon={<Plus size={14} strokeWidth={2} />}
              label={t("添加自选交易对")}
              size="dense"
              variant="outlined"
              disabled={isAdding}
            />
          </form>
          <OverlayPresence
            open={showSuggestions && (symbolCandidates.length > 0 || symbolCandidatesUnavailable || searchingSymbols)}
          >
            {showSuggestions && symbolCandidates.length > 0 ? (
              <ul className="sidebar__suggestions" data-overlay-surface="" aria-label={t("交易对候选")}>
                {symbolCandidates.map((candidate) => (
                  <li key={candidate.symbol}>
                    <button
                      type="button"
                      onClick={() => onAddCandidate(candidate.symbol)}
                      onKeyDown={handleSuggestKeyDown}
                      disabled={isAdding}
                    >
                      <strong>{candidate.symbol}</strong>
                      {candidate.inWatchlist ? <span>{t("已添加")}</span> : null}
                    </button>
                  </li>
                ))}
              </ul>
            ) : showSuggestions && symbolCandidatesUnavailable ? (
              <ul className="sidebar__suggestions" data-overlay-surface="" aria-label={t("交易对候选")}>
                <li>
                  <p data-testid="sidebar-suggestions-unavailable">
                    {t("这次没读到匹配的标的——这不代表目录里没有这个代码。")}
                  </p>
                </li>
              </ul>
            ) : showSuggestions && searchingSymbols ? (
              <ul className="sidebar__suggestions" data-overlay-surface="" aria-label={t("交易对候选")}>
                <li>
                  <p data-testid="sidebar-suggestions-searching" role="status">
                    {t("正在检索…")}
                  </p>
                </li>
              </ul>
            ) : null}
          </OverlayPresence>
        </div>
        {/* 固定高度槽位：提示出现/消失不得压缩下面的自选列表（若提示用条件渲染，
            一出一行，列表就少一行、整体往上跳）。空着时槽位仍在。
            live region 挂在**槽位**上而不是里面那句话上：新插入 DOM 的节点当 live region 不可靠
            （读屏可能根本不播），而这个槽位是常驻的。那句话可能是失败也可能是补全说明，
            所以用 polite——不为了"失败要 assertive"把成功提示也变成打断。 */}
        <div className="sidebar__feedback-slot" role="status" data-testid="sidebar-feedback-slot">
          {watchlistFeedback ? (
            <div className="sidebar__feedback" data-testid="sidebar-feedback">
              {formatErrorFact(watchlistFeedback)}
            </div>
          ) : null}
        </div>
        <div className="sidebar__section">
          <div
            ref={symbolListRef}
            className="symbol-list"
            role="group"
            aria-label={t("交易对列表")}
            aria-describedby={reorderEnabled ? "watchlist-order-hint" : undefined}
          >
            {reorderEnabled ? (
              // 键盘路径的说明：原生拖动对键盘不可达，Alt+↑/↓ 是同一件事的替代入口。
              <span className="sr-only" id="watchlist-order-hint">
                {t("拖动交易对可调整顺序；聚焦后按 Alt+方向键也能移动。")}
              </span>
            ) : null}
            {filteredSymbols.length > 0 ? (
              filteredSymbols.map((item) => (
                <SymbolCard
                  key={item.symbol}
                  item={item}
                  alertState={alertStateBySymbol.get(item.symbol)}
                  isSelected={selectedSymbolId === item.symbol}
                  onSelect={onSelectSymbol}
                  onRemove={onRemoveSymbol}
                  isRemoving={removingSymbols.has(item.symbol)}
                  showQuotes={showQuotes}
                  isReorderEnabled={reorderEnabled}
                  isDragging={reorder.draggingSymbol === item.symbol}
                  dropEdge={reorder.dropTarget?.symbol === item.symbol ? reorder.dropTarget.edge : null}
                  onDragStart={reorder.handleDragStart}
                  onDragOver={reorder.handleDragOver}
                  onDrop={reorder.handleDrop}
                  onDragEnd={reorder.handleDragEnd}
                  onMoveByKey={reorder.moveByKeyboard}
                />
              ))
            ) : watchlistPending ? (
              // 左栏说自选列表自己的加载态；主内容区不再重复这句话，只负责工作台能做什么。
              // 沿用文字 shimmer，不画骨架屏——骨架屏会承诺一张还不存在的图。
              <div className="sidebar-empty">
                <strong className="shimmer-text">{t("正在读取自选列表…")}</strong>
              </div>
            ) : (
              <div className="sidebar-empty">
                {/* 「一个都没有」与「筛掉了」是两件事：前者说暂无，后者不能那么说——
                    用户会以为自选被清空了（实机就因此以为删除不可用）。 */}
                <strong>{searchQuery.trim() ? t("没有匹配的交易对") : t("暂无自选交易对")}</strong>
                {searchQuery.trim() ? null : <span>{t("从上方搜索并添加交易对。")}</span>}
              </div>
            )}
          </div>
        </div>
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
                onClick={() => setActiveSettingsSection(section.id)}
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
          return (
            <Button
              key={item.id}
              className={`utility-link${isActive ? " is-active" : ""}`}
              variant="ghost"
              size="default"
              aria-current={isActive ? "page" : undefined}
              onClick={() => setMode(item.id)}
            >
              {t(item.label)}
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
