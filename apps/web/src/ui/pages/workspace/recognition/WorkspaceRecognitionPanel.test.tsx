import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { UiLanguageProvider } from "@/ui/lib/i18n/ui-language";
import "@/ui/testing/preload-en-copy";

import type { RecognitionItemResponse, RecognitionScanPayload } from "@/ui/domains/workspace/recognition-client";
import type { RecognitionFilter, WorkspaceRecognitionGroup } from "./use-workspace-recognition";
import { WorkspaceRecognitionPanel } from "./WorkspaceRecognitionPanel";

const SAMPLE_TRENDLINE: RecognitionItemResponse = {
  item_id: "rec_rising_1",
  category: "trend_channel",
  family: "rising_trendline",
  direction: "bullish",
  state: "testing",
  title: "上升支撑趋势线",
  freshness_label: "逼近测试",
  evidence: "3 次摆动触碰 · 跨度 34 根 · 当前投影 94250.00（距现价 -0.42%）",
  confluence_note: "与水平支阻互换位 94180.00 价格带重合",
  bars_ago: 0,
  score: 78,
  focus_start_time: "2026-06-01T00:00:00Z",
  focus_end_time: "2026-06-06T16:00:00Z",
  reference_price: "94250.00",
  preview_draft: {
    kind: "ray",
    anchors: [
      { time: "2026-06-01T00:00:00Z", price: "91200.00" },
      { time: "2026-06-04T08:00:00Z", price: "93100.00" },
    ],
    style: {},
    note: "[4h 识别] 上升支撑趋势线",
    visibility_mode: "all",
    visibility_timeframes: [],
    visibility_start_at: null,
    visibility_end_at: null,
  },
  adopt_draft: {
    kind: "ray",
    anchors: [
      { time: "2026-06-01T00:00:00Z", price: "91200.00" },
      { time: "2026-06-04T08:00:00Z", price: "93100.00" },
    ],
    style: {},
    note: "[4h 识别] 上升支撑趋势线",
    visibility_mode: "all",
    visibility_timeframes: [],
    visibility_start_at: null,
    visibility_end_at: null,
  },
  intrabar_status: "intact",
  intrabar_note: null,
};

const SAMPLE_DIVERGENCE: RecognitionItemResponse = {
  item_id: "rec_div_1",
  category: "signal_divergence",
  family: "divergence",
  direction: "bearish",
  state: "active",
  title: "MACD / RSI 常规顶背离",
  freshness_label: "右端确认 · 2 根前",
  evidence: "价格 96100.00 → 96850.00 · MACD 420.1 → 315.4",
  confluence_note: null,
  bars_ago: 2,
  score: 64,
  focus_start_time: "2026-06-03T00:00:00Z",
  focus_end_time: "2026-06-06T08:00:00Z",
  reference_price: "96850.00",
  preview_draft: {
    kind: "trend_line",
    anchors: [
      { time: "2026-06-03T00:00:00Z", price: "96100.00" },
      { time: "2026-06-06T08:00:00Z", price: "96850.00" },
    ],
    style: {},
    note: "[4h 识别] 常规顶背离",
    visibility_mode: "all",
    visibility_timeframes: [],
    visibility_start_at: null,
    visibility_end_at: null,
  },
  adopt_draft: {
    kind: "trend_line",
    anchors: [
      { time: "2026-06-03T00:00:00Z", price: "96100.00" },
      { time: "2026-06-06T08:00:00Z", price: "96850.00" },
    ],
    style: {},
    note: "[4h 识别] 常规顶背离",
    visibility_mode: "all",
    visibility_timeframes: [],
    visibility_start_at: null,
    visibility_end_at: null,
  },
  intrabar_status: "intact",
  intrabar_note: null,
};

function makeGroup(overrides: Partial<WorkspaceRecognitionGroup> = {}): WorkspaceRecognitionGroup {
  const items = [SAMPLE_TRENDLINE, SAMPLE_DIVERGENCE];
  const scan: RecognitionScanPayload = {
    symbol: "BTCUSDT",
    timeframe: "4h",
    scale: "standard",
    status: "ok",
    as_of: "2026-06-06T16:00:00Z",
    bars_scanned: 160,
    min_bars_required: 30,
    items,
  };
  const counts: Record<RecognitionFilter, number> = {
    all: 2,
    trend_channel: 1,
    sr_fib: 0,
    classic_pattern: 0,
    signal_divergence: 1,
  };
  return {
    scale: "standard",
    setScale: vi.fn(),
    categoryFilter: "all",
    setCategoryFilter: vi.fn(),
    previewGroup: false,
    togglePreviewGroup: vi.fn(),
    loadState: "success",
    loadError: null,
    retryScan: vi.fn(),
    scan,
    filteredItems: items,
    countsByCategory: counts,
    selectedItemId: null,
    hoveredItemId: null,
    setHoveredItemId: vi.fn(),
    selectItem: vi.fn(),
    adoptItem: vi.fn(),
    matchedAssetIds: new Map(),
    recognitionPreviews: [],
    viewportFocusRequest: null,
    ...overrides,
  };
}

afterEach(() => {
  cleanup();
});

describe("WorkspaceRecognitionPanel", () => {
  it("renders recognized structures, confluence notes, preview toggle, adopt, and ask-assistant actions", () => {
    const onAskInChat = vi.fn();
    const group = makeGroup({
      matchedAssetIds: new Map([["rec_div_1", "asset_existing"]]),
    });

    render(<WorkspaceRecognitionPanel symbol="BTCUSDT" timeframe="4h" recognition={group} onAskInChat={onAskInChat} />);

    expect(screen.getByText("上升支撑趋势线")).toBeTruthy();
    expect(screen.getByText(/与水平支阻互换位 94180\.00 价格带重合/)).toBeTruthy();
    expect(screen.getByText("MACD / RSI 常规顶背离")).toBeTruthy();

    // 未落图的趋势线显示「上图」，已匹配画布图层的背离显示「已在画布」
    const adoptButtons = screen.getAllByRole("button", { name: "上图" });
    expect(adoptButtons.length).toBe(1);
    fireEvent.click(adoptButtons[0]!);
    expect(group.adoptItem).toHaveBeenCalledWith(SAMPLE_TRENDLINE);

    const onCanvasBtn = screen.getByRole("button", { name: "已在画布" });
    fireEvent.click(onCanvasBtn);
    expect(group.adoptItem).toHaveBeenCalledWith(SAMPLE_DIVERGENCE);

    // 「预览本组」位于列表顶部轻量工具条，与头部 5 项分类标签分离
    const toolbar = screen.getByTestId("recognition-toolbar");
    expect(toolbar.textContent).toContain("共 2 项结构");
    fireEvent.click(screen.getByRole("button", { name: "预览本组" }));
    expect(group.togglePreviewGroup).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("radio", { name: "大结构" }));
    expect(group.setScale).toHaveBeenCalledWith("macro");

    // 点击「问助手」带出包含交易对、本地化周期、标题与共振备注的追问草稿
    const askButtons = screen.getAllByRole("button", { name: "问助手" });
    fireEvent.click(askButtons[0]!);
    expect(onAskInChat).toHaveBeenCalledTimes(1);
    const sentPrompt = String(onAskInChat.mock.calls[0]?.[0] ?? "");
    expect(sentPrompt).toContain("BTCUSDT");
    expect(sentPrompt).toContain("4小时");
    expect(sentPrompt).toContain("上升支撑趋势线");
  });

  it("renders English UI copy cleanly with zero untranslated CJK chrome", () => {
    const enItem: RecognitionItemResponse = {
      ...SAMPLE_TRENDLINE,
      title: "Rising Support Trendline",
      freshness_label: "Testing level",
      evidence: "3 swing touches · 34 bars · projected 94250.00 (-0.42%)",
      confluence_note: "Aligns with Horizontal S/R Flip 94180.00",
    };
    const group = makeGroup({
      filteredItems: [enItem],
      scan: {
        symbol: "BTCUSDT",
        timeframe: "4h",
        scale: "standard",
        status: "ok",
        as_of: "2026-06-06T16:00:00Z",
        bars_scanned: 160,
        min_bars_required: 30,
        items: [enItem],
      },
    });

    const { container } = render(
      <UiLanguageProvider initialLanguage="en-US">
        <WorkspaceRecognitionPanel symbol="BTCUSDT" timeframe="4h" recognition={group} onAskInChat={vi.fn()} />
      </UiLanguageProvider>,
    );

    expect(screen.getByRole("button", { name: "Add to chart" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask assistant" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Preview group" })).toBeTruthy();
    expect(screen.getByTestId("recognition-toolbar").textContent).toContain("1 structure");
    expect(/[\u4e00-\u9fff]/.test(container.textContent ?? "")).toBe(false);
  });

  it("offers a direct symbol-scoped market data action when closed bars are insufficient", () => {
    const onOpenMarketData = vi.fn();
    const group = makeGroup({
      filteredItems: [],
      scan: {
        symbol: "ETHUSDT",
        timeframe: "1d",
        scale: "macro",
        status: "insufficient_bars",
        as_of: null,
        bars_scanned: 12,
        min_bars_required: 60,
        items: [],
      },
    });

    render(
      <WorkspaceRecognitionPanel
        symbol="ETHUSDT"
        timeframe="1d"
        recognition={group}
        onOpenMarketData={onOpenMarketData}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "下载 ETHUSDT 历史" }));
    expect(onOpenMarketData).toHaveBeenCalledWith({ focusSymbol: "ETHUSDT", scope: "focus" });
  });
});
