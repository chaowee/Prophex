import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import {
  deleteMarketStore,
  loadMarketStorage,
  type MarketStorageReportResponse,
} from "@/ui/domains/settings/market-data-client";

/**
 * 行情库「存储」区的状态机：读容量读数、逐个删除、删完重读。
 *
 * 三条纪律与同目录的其它 hook 一致：
 * - 读数只有一个来源（网关），删除成功后**重读**而不是本地估算"少了一个"；
 * - 删除失败时确认态**不消失**——那一次请求还没落地，把界面退回原样等于把失败藏起来；
 * - 浮层关闭/组件卸载时中止读数请求；删除请求不因关浮层而中止（服务端可能已经删了，
 *   中止只会让客户端假装没发生）。
 */
export function useMarketStorage({
  open,
  onDeleted,
}: {
  open: boolean;
  /** 删成功之后要重读的那一层（覆盖读数），由调用方决定重读什么。 */
  onDeleted: () => void;
}) {
  const [report, setReport] = useState<MarketStorageReportResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ErrorFact | null>(null);
  const [confirmingSymbol, setConfirmingSymbol] = useState<string | null>(null);
  const [deletingSymbol, setDeletingSymbol] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<ErrorFact | null>(null);
  const loadRequestRef = useRef<AbortController | null>(null);
  const deleteRequestRef = useRef<AbortController | null>(null);
  const onDeletedRef = useRef(onDeleted);
  onDeletedRef.current = onDeleted;

  const load = useCallback(async () => {
    loadRequestRef.current?.abort();
    const request = new AbortController();
    loadRequestRef.current = request;
    setLoading(true);
    setError(null);
    try {
      const next = await loadMarketStorage({ signal: request.signal });
      if (loadRequestRef.current !== request) return;
      setReport(next);
    } catch (failure) {
      if (loadRequestRef.current !== request) return;
      setError(gatewayErrorFact(failure, "行情库"));
    } finally {
      if (loadRequestRef.current === request) {
        loadRequestRef.current = null;
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (open) {
      void load();
      return;
    }
    loadRequestRef.current?.abort();
    loadRequestRef.current = null;
    setConfirmingSymbol(null);
    setDeleteError(null);
  }, [open, load]);

  useEffect(
    () => () => {
      loadRequestRef.current?.abort();
      loadRequestRef.current = null;
      // 删除请求只在卸载时中止：关闭浮层不等于取消一次已经在服务端发生的删除。
      deleteRequestRef.current?.abort();
      deleteRequestRef.current = null;
    },
    [],
  );

  const askDelete = useCallback((symbol: string) => {
    setDeleteError(null);
    setConfirmingSymbol(symbol);
  }, []);

  const cancelDelete = useCallback(() => {
    if (deletingSymbol !== null) return;
    setConfirmingSymbol(null);
  }, [deletingSymbol]);

  const confirmDelete = useCallback(async () => {
    const symbol = confirmingSymbol;
    if (symbol === null || deletingSymbol !== null) return;
    const request = new AbortController();
    deleteRequestRef.current = request;
    setDeletingSymbol(symbol);
    setDeleteError(null);
    try {
      await deleteMarketStore(symbol, { signal: request.signal });
      setConfirmingSymbol(null);
      // 先重读存储、再通知覆盖层：两块读数来自同一次删除，不能只更新其中一块。
      await load();
      onDeletedRef.current();
    } catch (failure) {
      if (request.signal.aborted) return;
      logger.warn("market store delete failed", { symbol, error: String(failure) });
      setDeleteError(gatewayErrorFact(failure, "行情库"));
    } finally {
      if (deleteRequestRef.current === request) {
        deleteRequestRef.current = null;
        setDeletingSymbol(null);
      }
    }
  }, [confirmingSymbol, deletingSymbol, load]);

  return {
    report,
    loading,
    error,
    confirmingSymbol,
    deletingSymbol,
    deleteError,
    load,
    askDelete,
    cancelDelete,
    confirmDelete,
  };
}
