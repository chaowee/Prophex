import { useEffect, useRef, useState } from "react";

import { loadMarketSymbols, type MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";

/** 打字时的防抖：每次按键都打网关没有必要。 */
const SEARCH_DEBOUNCE_MS = 250;
const SEARCH_LIMIT = 8;
/** 单字符起搜：网关目录按精确匹配与 `<BASE>USDT` 置顶排序，单字母标的（如 S/W）可直接命中。 */
const MIN_QUERY_LENGTH = 1;

/**
 * 自选输入框的候选来源：问网关的标的目录（片段匹配），只负责"给候选"。
 * 加不加、加哪个仍由用户按下回车或点候选决定。
 */
export function useSymbolSearch(query: string) {
  const [candidates, setCandidates] = useState<MarketSymbolsResponseItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  // 这一次问目录**没读到**答案：与"读了，目录里没有匹配的"是两件事（§2）。
  const [candidatesUnavailable, setCandidatesUnavailable] = useState(false);
  const sequenceRef = useRef(0);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < MIN_QUERY_LENGTH) {
      sequenceRef.current += 1;
      setCandidates([]);
      setCandidatesUnavailable(false);
      setIsSearching(false);
      return;
    }
    const sequence = ++sequenceRef.current;
    const controller = new AbortController();
    setCandidates([]);
    setCandidatesUnavailable(false);
    setIsSearching(true);
    const timer = window.setTimeout(() => {
      void loadMarketSymbols({ q: trimmed, limit: SEARCH_LIMIT, signal: controller.signal })
        .then((items) => {
          if (sequenceRef.current !== sequence) return;
          setCandidates(items);
          setCandidatesUnavailable(false);
        })
        .catch(() => {
          // 候选搜索失败不弹错（用户输入还在，回车路径会给出如实的失败原因）。
          // 列表清掉——那是**上一个查询片段**的答案，留着就是拿它冒充这个片段的结果；
          // 但浮层不许空着不说话，所以另立一格说"这次没读到"，而不是让人以为目录里没有。
          if (sequenceRef.current !== sequence) return;
          setCandidates([]);
          setCandidatesUnavailable(true);
        })
        .finally(() => {
          if (sequenceRef.current === sequence) setIsSearching(false);
        });
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  return { candidates, isSearching, candidatesUnavailable };
}
