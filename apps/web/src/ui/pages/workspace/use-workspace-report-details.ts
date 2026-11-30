import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { loadReportDetail, type ReportRecordResponse } from "./report-client";
import { shouldLoadReportDetail } from "./workspace-controller-utils";

/**
 * 报告详情那一份缓存：状态、在飞的复读、代际门，以及"选中项没有详情就补读一次"的效应。
 *
 * 从 `useWorkspaceController` 拆出来沿用的是 `use-task-events` 那次的做法：控制器顶在 500 行预算上，
 * 而这一族与其余状态之间只有"读它的缓存 / 命令它作废"两种接触面。
 * `reports` 进复读效应的依赖是有意的——任务落地会原地更新报告，而列表刷新就是那次作废的信号。
 */

/** 删掉一格；本来就没有那一格时返回原对象（不触发无谓的重渲染）。 */
function withoutKey<T>(current: Record<string, T>, key: string): Record<string, T> {
  if (!(key in current)) return current;
  const next = { ...current };
  delete next[key];
  return next;
}

export function useWorkspaceReportDetails(options: { selectedReportId: string; reports: ReportRecordResponse[] }) {
  const { selectedReportId, reports } = options;
  const [reportDetails, setReportDetails] = useState<Record<string, ReportRecordResponse>>({});
  const [reportDetailErrors, setReportDetailErrors] = useState<Record<string, ErrorFact>>({});
  const [loadingReportIds, setLoadingReportIds] = useState<Set<string>>(() => new Set());
  // 本会话内已成功删除的报告：详情复读必须跳过它们，否则会为刚删掉的报告再发一次请求。
  const deletedReportIdsRef = useRef<Set<string>>(new Set());
  const generationRef = useRef(0);
  const controllersRef = useRef(new Map<string, AbortController>());
  // 任务落地后报告可能在原地更新，而列表里的 updated_at 未必已反映出来：这些报告的
  // 详情缓存按"已作废"处理，复读效应会为重读它们破一次例。
  const staleReportIdsRef = useRef<Set<string>>(new Set());
  // 已经**试过**的 id（成功或失败都算）。失败的详情不进缓存，于是"选中项没有详情就补读一次"
  // 那条判据会一直成立，而 `finally` 里的 `setLoadingReportIds` 每次都造一个新 Set ⇒ 每一次渲染
  // 都再发一次请求（实机表现是 React 的 `Maximum update depth exceeded`）。
  // 失效的时机只有三个：换交易对（`resetReportDetails`）、任务落地（`markReportStale`）、
  // 以及用户显式重试（控制器那条路直接调 `loadReportDetails`，不经过这个集合）。
  const attemptedReportIdsRef = useRef<Set<string>>(new Set());

  const loadReportDetails = useCallback(async (reportId: string) => {
    const generation = generationRef.current;
    controllersRef.current.get(reportId)?.abort();
    const controller = new AbortController();
    controllersRef.current.set(reportId, controller);
    setLoadingReportIds((current) => new Set(current).add(reportId));
    setReportDetailErrors((current) => withoutKey(current, reportId));
    try {
      const detail = await loadReportDetail(reportId, { signal: controller.signal });
      if (generationRef.current === generation && !controller.signal.aborted) {
        setReportDetails((current) => ({ ...current, [reportId]: detail }));
        staleReportIdsRef.current.delete(reportId);
      }
      return detail;
    } catch (error) {
      if (generationRef.current === generation && !controller.signal.aborted)
        setReportDetailErrors((current) => ({ ...current, [reportId]: gatewayErrorFact(error, "报告详情") }));
      throw error;
    } finally {
      if (controllersRef.current.get(reportId) === controller) controllersRef.current.delete(reportId);
      if (generationRef.current === generation)
        setLoadingReportIds((current) => {
          const next = new Set(current);
          next.delete(reportId);
          return next;
        });
    }
  }, []);

  /** 任务把报告写完了：显式作废那一格的缓存，让下面那个复读效应重读它。 */
  const markReportStale = useCallback((reportId: string) => {
    staleReportIdsRef.current.add(reportId);
    // 作废同时允许重读：这也是"上一次读失败过"之后唯一的自动补救路径。
    attemptedReportIdsRef.current.delete(reportId);
  }, []);

  /** 删除成功了：这一格再也不能被读出来，也不能被复读。 */
  const markReportDeleted = useCallback((reportId: string) => {
    deletedReportIdsRef.current.add(reportId);
    setReportDetails((current) => withoutKey(current, reportId));
    setReportDetailErrors((current) => withoutKey(current, reportId));
  }, []);

  const isReportDeleted = useCallback((reportId: string) => deletedReportIdsRef.current.has(reportId), []);

  /** 换交易对 = 换一份缓存：在飞的请求作废，两格记录一起清空。 */
  const resetReportDetails = useCallback(() => {
    setReportDetails({});
    setReportDetailErrors({});
    deletedReportIdsRef.current = new Set();
    staleReportIdsRef.current = new Set();
    attemptedReportIdsRef.current = new Set();
    controllersRef.current.forEach((controller) => controller.abort());
    controllersRef.current.clear();
    setLoadingReportIds(new Set());
    generationRef.current += 1;
  }, []);

  useEffect(() => {
    if (
      !shouldLoadReportDetail({
        selectedReportId,
        hasDetail: Boolean(reportDetails[selectedReportId]),
        needsRefresh: staleReportIdsRef.current.has(selectedReportId),
        deletedReportIds: deletedReportIdsRef.current,
        // 已经试过一次（哪怕失败了）就不在这个效应里自动重试：那正是上面那个渲染循环的来路。
        alreadyAttempted: attemptedReportIdsRef.current.has(selectedReportId),
      })
    )
      return;
    // 同一个 id 的请求还在飞时不要再发（例如列表刚刷新过、上一轮复读还没落地）。
    if (controllersRef.current.has(selectedReportId)) return;
    attemptedReportIdsRef.current.add(selectedReportId);
    void loadReportDetails(selectedReportId).catch((error: unknown) => {
      logger.debug("auto report detail load failed", { reportId: selectedReportId, error: String(error) });
    });
  }, [loadReportDetails, reportDetails, reports, selectedReportId]);

  return {
    reportDetails,
    reportDetailErrors,
    loadingReportIds,
    loadReportDetails,
    markReportStale,
    markReportDeleted,
    isReportDeleted,
    resetReportDetails,
  };
}
