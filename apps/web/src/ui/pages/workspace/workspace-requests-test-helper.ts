import { settingsResponse } from "@/ui/domains/settings/settings-response-test-helper";
import type { MarketChartResponse, MarketSymbolDetailResponse } from "@/ui/domains/workspace/market-client";
import type { ReportListPage, ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";

/**
 * `WorkspacePage.test.tsx` 的请求桩夹具。
 *
 * 为什么参数只声明"用到的那一个方法"而不是 vitest 的 `Mock<...>`：夹具只需要 `mockResolvedValue`，
 * 结构类型让真实的 `vi.fn<typeof loadX>()` 天然满足，也让这个文件不必知道测试是怎么造桩的。
 * **不在**这里放 `vi.mock` / `vi.hoisted`：那是 hoisting 契约，必须留在测试文件里。
 */
interface ResolvableClientStubs {
  loadMarketChart: { mockResolvedValue: (value: MarketChartResponse) => unknown };
  loadMarketDetail: { mockResolvedValue: (value: MarketSymbolDetailResponse) => unknown };
  loadReportDetail: { mockResolvedValue: (value: ReportRecordResponse) => unknown };
  loadReports: { mockResolvedValue: (value: ReportListPage) => unknown };
  loadActiveTask: { mockResolvedValue: (value: TaskResponse | null) => unknown };
  loadSettings: { mockResolvedValue: (value: ReturnType<typeof settingsResponse>) => unknown };
}

/** 把工作台会发的每一类请求都置为"成功且内容最小合法"。 */
export function resolveWorkspaceRequests(stubs: ResolvableClientStubs): void {
  stubs.loadMarketChart.mockResolvedValue({
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: [],
    data_source: "live",
    market_available: true,
    status_message: null,
    snapshot_at: null,
    status_code: null,
    refreshed_at: null,
    // 完整性声明是必填的。
    coverage: { missing: [] },
  });
  stubs.loadMarketDetail.mockResolvedValue({
    symbol: "BTCUSDT",
    header: { title: "BTCUSDT", meta: "" },
    market: { price: "100", badges: [], levels: [] },
    data_source: "live",
    market_available: true,
    status_message: null,
    snapshot_at: null,
    status_code: null,
    refreshed_at: null,
  });
  // 详情接口**不返回 null**（`loadReportDetail` 的返回类型就是 `ReportRecordResponse`）。
  // 这里原先是 `mockResolvedValue(null)`，靠裸 `vi.fn()` 逃过了检查——而控制器会把它直接
  // 塞进 `reportDetails`（`Record<string, ReportRecordResponse>`），等于在运行期造了一个
  // 类型不允许的状态。给一份最小合法记录。
  stubs.loadReportDetail.mockResolvedValue({
    report_id: "rpt-1",
    task_id: "task-1",
    symbol: "BTCUSDT",
    status: "completed",
    output_language: "zh-CN",
    created_at: "2026-07-19T00:00:00Z",
    updated_at: "2026-07-19T00:00:00Z",
    document_no: null,
    content_scope: null,
    summary: null,
    digest: null,
    structured_levels: null,
    price_ladder: [],
    signal_events: [],
    persona_views: [],
    sentiment_states: null,
    execution_plans: null,
    segment_context: null,
    timeframe_alignment: null,
    position_result: null,
    quality_score: null,
    quality_issues: [],
    data_quality: null,
    derivatives_context: null,
    reference: null,
    partial_reason: null,
    failed_stage: null,
    degraded_stages: [],
    provenance: null,
    live_price: null,
    live_price_at: null,
    older_report_id: null,
    newer_report_id: null,
    strategic_anchor_id: null,
    strategic_anchor_title: null,
    strategic_anchor_bias: null,
    strategic_tension: null,
    user_decision: null,
  });
  // 列表信封带真总数：`total` 与 `items` 同源，翻页判据读它。
  stubs.loadReports.mockResolvedValue({ items: [], total: 0 });
  stubs.loadActiveTask.mockResolvedValue(null);
  // 夹具默认**不带** `capabilities`（旧网关不返回这一块）→ 附件入口关闭；
  // 需要它的用例自己 `mockResolvedValue(settingsResponse({ capabilities: {...} }))`。
  stubs.loadSettings.mockResolvedValue(settingsResponse());
}
