import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { loadReports, type ReportRecordResponse } from "./report-client";

/**
 * 报告列表域：这个交易对的报告清单、选中项、以及"往前翻一页"。
 *
 * 从控制器里抽出来有两个理由：那份文件顶着 500 行预算；而这几格本来就自成一件东西——
 * "列表读到哪了、选的是哪一份、还有没有更早的"。谁需要它：详情读取（按选中 id）、画布建议
 * （最近一份）、右栏列表与本次参考的历史报告弹窗（候选）。**它不持有** `referenceReportId`（那是本次
 * 分析要拿谁当上下文，属于分析那一侧）——列表读不到时由调用方撤回那份选择（见 `onListLost`）。
 */
export function useWorkspaceReports({
  selectedSymbolId,
  onListLost,
}: {
  selectedSymbolId: string;
  /** 列表这次读失败时通知调用方（引用选择要一起撤：屏幕说没有、发出去却有是静默的分歧）。 */
  onListLost: () => void;
}) {
  const [reports, setReports] = useState<ReportRecordResponse[]>([]);
  // 拉取失败必须有自己的状态：否则 catch 里的 setReports([]) 会被渲染成
  // 「暂无分析报告」，让用户以为报告丢了（实际是请求失败）。
  const [reportsError, setReportsError] = useState<ErrorFact | null>(null);
  const [reportsLoadedSymbol, setReportsLoadedSymbol] = useState<string | null>(null);
  // 网关给的真总数（与列表同源）：有了它，"还有更多"才是事实而不是猜的。
  const [reportsTotal, setReportsTotal] = useState(0);
  const [isLoadingMoreReports, setIsLoadingMoreReports] = useState(false);
  // 翻页失败只影响"再看更早的"这一件事：它有自己的位置（「加载更早的」那一行旁边），
  // 不并进列表级的失败态——那会把"列表读不到"与"下一页读不到"说成同一件事。
  const [loadMoreReportsError, setLoadMoreReportsError] = useState<ErrorFact | null>(null);
  const [selectedReportId, setSelectedReportId] = useState("");
  const [referenceReports, setReferenceReports] = useState<ReportRecordResponse[]>([]);
  const requestSequenceRef = useRef(0);
  const activeSymbolRef = useRef(selectedSymbolId);
  const loadingMoreRef = useRef(false);
  activeSymbolRef.current = selectedSymbolId;

  const refreshReports = useCallback(
    (selectLatest = false) => {
      if (!selectedSymbolId) return;
      const sequence = ++requestSequenceRef.current;
      void loadReports({ symbol: selectedSymbolId, limit: 100 })
        .then((page) => {
          if (requestSequenceRef.current !== sequence) return;
          setReportsError(null);
          setReportsLoadedSymbol(selectedSymbolId);
          setReports(page.items);
          setReportsTotal(page.total);
          setReferenceReports(page.items.filter((item) => item.status === "completed" || item.status === "partial"));
          // 选中项只在这里写状态：详情读取由 `use-workspace-report-details` 里那条复读效应统一发起
          // （判据 `shouldLoadReportDetail`），这里再"顺手"读一次就是一次挂载白跑一份详情。
          setSelectedReportId((current) => {
            const next =
              selectLatest || !page.items.some((item) => item.report_id === current)
                ? (page.items[0]?.report_id ?? "")
                : current;
            return next;
          });
        })
        .catch((error: unknown) => {
          if (requestSequenceRef.current === sequence) {
            setReports([]);
            setReportsTotal(0);
            setReferenceReports([]);
            setSelectedReportId("");
            onListLost();
            setReportsError(gatewayErrorFact(error, "报告列表"));
          }
        });
    },
    [selectedSymbolId, onListLost],
  );

  /**
   * 往前翻一页：`offset = 已载入数`，按 `report_id` 去重后追加。
   *
   * 去重不是防御性代码：报告随时可能在前面新增，offset 分页会因为位移把同一条再给一次——
   * 按 id 合并之后，"屏幕上同一条出现两遍"不会发生。总数以网关这次给的为准。
   */
  const loadMoreReports = useCallback(() => {
    if (!selectedSymbolId || isLoadingMoreReports || loadingMoreRef.current) return;
    const offset = reports.length;
    if (offset === 0) return;
    const requestSymbol = selectedSymbolId;
    const generation = requestSequenceRef.current;
    loadingMoreRef.current = true;
    setIsLoadingMoreReports(true);
    setLoadMoreReportsError(null);
    void loadReports({ symbol: requestSymbol, limit: 100, offset })
      .then((page) => {
        if (activeSymbolRef.current !== requestSymbol || requestSequenceRef.current !== generation) return;
        setReportsTotal(page.total);
        setReports((current) => {
          const known = new Set(current.map((item) => item.report_id));
          const nextItems = [...current, ...page.items.filter((item) => !known.has(item.report_id))];
          setReferenceReports(nextItems.filter((item) => item.status === "completed" || item.status === "partial"));
          return nextItems;
        });
      })
      .catch((error: unknown) => {
        if (activeSymbolRef.current !== requestSymbol || requestSequenceRef.current !== generation) return;
        setLoadMoreReportsError(gatewayErrorFact(error, "更早的报告"));
      })
      .finally(() => {
        if (activeSymbolRef.current === requestSymbol && requestSequenceRef.current === generation) {
          loadingMoreRef.current = false;
          setIsLoadingMoreReports(false);
        }
      });
  }, [selectedSymbolId, isLoadingMoreReports, reports.length]);

  // 交易对作用域：换币时把列表、选中、翻页那几格一起清掉（漏掉它们会把上一个币的总数、
  // 失败句或在飞旗标带过来），然后立刻读新币的列表。
  useEffect(() => {
    loadingMoreRef.current = false;
    setReferenceReports([]);
    setReports([]);
    setReportsError(null);
    setReportsTotal(0);
    setLoadMoreReportsError(null);
    setIsLoadingMoreReports(false);
    setSelectedReportId("");
    refreshReports(true);
  }, [refreshReports, selectedSymbolId]);

  return {
    reports,
    reportsError,
    reportsLoaded: reportsLoadedSymbol === selectedSymbolId,
    reportsTotal,
    hasMoreReports: reports.length > 0 && reports.length < reportsTotal,
    isLoadingMoreReports,
    loadMoreReports,
    loadMoreReportsError,
    selectedReportId,
    setSelectedReportId,
    referenceReports,
    refreshReports,
  };
}
