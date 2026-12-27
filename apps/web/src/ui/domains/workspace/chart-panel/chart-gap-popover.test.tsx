import { fireEvent, render, screen } from "@testing-library/react";
import { createRef } from "react";
import { describe, expect, it, vi } from "vitest";

import type { ChartGapRun } from "./chart-types";
import { groupChartGaps, summarizeChartGaps } from "./chart-gap-model";
import { ChartGapPopover, ChartGapTrigger } from "./chart-gap-popover";

const TWO_PENDING_GAPS: ChartGapRun[] = [
  {
    declaration: "declared",
    reason: "pending_fill",
    start: "2026-11-21T03:45:00Z",
    missing: 109,
    intervalMs: 900_000,
    segmentId: "2026-11-21T03:45:00Z",
  },
  {
    declaration: "declared",
    reason: "pending_fill",
    start: "2026-11-22T07:30:00Z",
    missing: 4,
    intervalMs: 900_000,
    segmentId: "2026-11-22T07:30:00Z",
  },
];

describe("chart-gap-popover", () => {
  it("summarizes one gap by bar count and multiple gaps by segment + total count", () => {
    expect(summarizeChartGaps([TWO_PENDING_GAPS[0]!])).toBe("缺 109 根");
    expect(summarizeChartGaps(TWO_PENDING_GAPS)).toBe("缺 2 段 · 113 根");
  });

  it("groups runs by reason and states each heading exactly once", () => {
    const offlineGroups = groupChartGaps(TWO_PENDING_GAPS, true);
    expect(offlineGroups).toHaveLength(1);
    expect(offlineGroups[0]?.heading).toBe("待实时行情恢复后自动补齐");
    expect(offlineGroups[0]?.items).toHaveLength(2);
    expect(offlineGroups[0]?.items[0]?.countLabel).toBe("109 根");
    expect(offlineGroups[0]?.items[1]?.countLabel).toBe("4 根");

    const liveGroups = groupChartGaps(
      [
        {
          declaration: "declared",
          reason: "pending_fill",
          start: "2026-09-24T03:00:00Z",
          missing: 3,
          intervalMs: 3_600_000,
          segmentId: "2026-09-24T03:00:00Z",
        },
        {
          declaration: "declared",
          reason: "outside_auto_fill",
          start: "2026-09-01T00:00:00Z",
          missing: 24,
          intervalMs: 3_600_000,
          segmentId: "2026-09-01T00:00:00Z",
        },
        {
          declaration: "declared",
          reason: "beyond_upstream",
          start: "2019-01-01T00:00:00Z",
          missing: 24,
          intervalMs: 3_600_000,
          segmentId: "2019-01-01T00:00:00Z",
        },
        {
          declaration: "declared",
          reason: "upstream_empty",
          start: "2026-08-01T00:00:00Z",
          missing: 2,
          intervalMs: 3_600_000,
          segmentId: "2026-08-01T00:00:00Z",
        },
        {
          declaration: "undeclared",
          reason: null,
          start: "2026-07-01T00:00:00Z",
          missing: 1,
          intervalMs: 3_600_000,
          segmentId: "2026-07-01T00:00:00Z",
        },
        {
          declaration: "unverified",
          reason: null,
          start: "2026-06-01T00:00:00Z",
          missing: 1,
          intervalMs: 3_600_000,
          segmentId: "2026-06-01T00:00:00Z",
        },
      ],
      false,
    );
    expect(liveGroups.map((group) => group.heading)).toEqual([
      "正在自动回补，补齐后会自动接回",
      "不在自动补数范围，可在「设置 › 行情数据」下载",
      "早于上游最早的一根 K 线，该区间无历史数据",
      "上游确认该区间没有 K 线",
      "这段缺口没有原因声明",
      "窗口内存在缺失区间",
    ]);
  });

  it("renders a single missing bar as one timestamp, never t → t", () => {
    const groups = groupChartGaps(
      [
        {
          declaration: "declared",
          reason: "pending_fill",
          start: "2026-11-24T12:00:00Z",
          missing: 1,
          intervalMs: 14_400_000,
          segmentId: "2026-11-24T12:00:00Z",
        },
      ],
      false,
      undefined,
      "Asia/Shanghai",
    );

    expect(groups[0]?.items[0]?.range).toBe("11-24 20:00");
    expect(groups[0]?.items[0]?.range).not.toContain("→");
  });

  it("renders a multi-bar run as first-to-last missing bar open time", () => {
    const groups = groupChartGaps(
      [
        {
          declaration: "declared",
          reason: "pending_fill",
          start: "2026-11-24T12:00:00Z",
          missing: 2,
          intervalMs: 14_400_000,
          segmentId: "2026-11-24T12:00:00Z",
        },
      ],
      false,
      undefined,
      "Asia/Shanghai",
    );

    expect(groups[0]?.items[0]?.range).toBe("11-24 20:00 → 11-25 00:00");
  });

  it("renders the compact trigger and dismisses the popover on Escape", () => {
    const triggerRef = createRef<HTMLButtonElement>();
    const onToggle = vi.fn();
    const onDismiss = vi.fn();

    render(
      <div>
        <ChartGapTrigger gaps={TWO_PENDING_GAPS} onToggle={onToggle} open ref={triggerRef} />
        <ChartGapPopover
          gaps={TWO_PENDING_GAPS}
          onDismiss={onDismiss}
          sourceUnavailable
          timezone="Asia/Shanghai"
          triggerRef={triggerRef}
        />
      </div>,
    );

    expect(screen.getByTestId("chart-gap-trigger").textContent).toContain("缺 2 段 · 113 根");
    const popover = screen.getByTestId("chart-gap-popover");
    expect(popover.textContent).toContain("待实时行情恢复后自动补齐");
    expect(popover.querySelectorAll(".chart-panel__gap-row")).toHaveLength(2);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(onDismiss).toHaveBeenCalledWith("escape");
  });

  it("opens local market data management from the gap popover footer and dismisses the popover", () => {
    const triggerRef = createRef<HTMLButtonElement>();
    const onDismiss = vi.fn();
    const onOpenMarketData = vi.fn();

    render(
      <ChartGapPopover
        gaps={TWO_PENDING_GAPS}
        onDismiss={onDismiss}
        onOpenMarketData={onOpenMarketData}
        sourceUnavailable={false}
        timezone="Asia/Shanghai"
        triggerRef={triggerRef}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "管理本地行情数据…" }));
    expect(onDismiss).toHaveBeenCalledWith("outside");
    expect(onOpenMarketData).toHaveBeenCalledTimes(1);
  });
});
