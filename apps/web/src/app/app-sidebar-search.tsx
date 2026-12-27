import { useEffect, useRef, useState, type RefObject } from "react";
import { Plus } from "lucide-react";

import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { IconButton } from "@/ui/primitives/icon-button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";
import { TextInput } from "@/ui/primitives/text-input";

interface SidebarSearchProps {
  searchInputRef?: RefObject<HTMLInputElement | null>;
  searchQuery: string;
  onSearchQueryChange: (value: string) => void;
  isAdding: boolean;
  onAddSymbol: () => void;
  onAddCandidate: (symbol: string) => void;
  symbolCandidates: Array<{ symbol: string; inWatchlist: boolean }>;
  symbolCandidatesUnavailable: boolean;
  searchingSymbols: boolean;
  watchlistFeedback: MessageFact | null;
}

export function SidebarSearch({
  searchInputRef,
  searchQuery,
  onSearchQueryChange,
  isAdding,
  onAddSymbol,
  onAddCandidate,
  symbolCandidates,
  symbolCandidatesUnavailable,
  searchingSymbols,
  watchlistFeedback,
}: SidebarSearchProps) {
  const t = useT();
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
      if (hasSuggestionDropdown) {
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

  return (
    <>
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
        <OverlayPresence open={showSuggestions && hasSuggestionDropdown}>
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
    </>
  );
}
