import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const checkState: { current: unknown } = { current: null };
vi.mock("../use-indicator-check", () => ({
  useIndicatorCheck: () => checkState.current,
}));

const factsState = {
  current: {
    lanes: new Map(),
    unavailable: [] as string[],
    loading: false,
    error: null as string | null,
  },
};
vi.mock("../use-lane-facts", () => ({
  useLaneFacts: () => factsState.current,
}));

import { AnalysisTimeframeModal } from "./AnalysisTimeframeModal";
import { TechnicalInputsModal } from "./TechnicalInputsModal";
import { TECHNICAL_INPUT_ITEMS } from "../constants";
import type { IndicatorCheckState } from "../use-indicator-check";
import type { DebugIndicatorsResponse } from "@/generated/gateway-response-contracts";

function loadedState(overrides: Partial<DebugIndicatorsResponse> = {}): IndicatorCheckState {
  return {
    data: {
      symbol: "BTCUSDT",
      timeframe: "1h",
      indicator_mode: "preset",
      candle_count: 600,
      last_bar_ts: "2026-07-19T04:00:00Z",
      ready_count: 26,
      warming_up_count: 0,
      indicators: {},
      coverage: [],
      ...overrides,
    },
    isLoading: false,
    error: null,
    errorRetryable: false,
    retry: vi.fn(),
  };
}

const baseProps = {
  open: true,
  onOpenChange: vi.fn(),
  selectedSymbolId: "BTCUSDT",
  analysisTimeframe: "1h" as const,
  referenceTimeframes: ["4h", "1d"] as const,
  objectiveTimeframe: "4h" as const,
};

function openTab(name: string) {
  fireEvent.click(screen.getByRole("tab", { name }));
}

describe("technical inputs modal", () => {
  it("lists every payload block with its member summary, without comparison states", () => {
    // /：注入清单回答“注入了哪些块、块里有什么”。状态、note 与「为什么」都不住在这里。
    checkState.current = loadedState();
    render(<TechnicalInputsModal {...baseProps} />);

    const dialog = screen.getByRole("dialog", { name: "技术输入" });
    expect(dialog.className).toContain("technical-inputs-modal");
    expect(screen.getAllByTestId(/^input-row-/)).toHaveLength(TECHNICAL_INPUT_ITEMS.length);
    for (const item of TECHNICAL_INPUT_ITEMS) {
      const row = screen.getByTestId(`input-row-${item.key}`);
      expect(row.querySelector(".overlay-input-row__name")?.textContent).toBe(item.label);
      if (item.key === "indicator_readings") {
        expect(row.querySelector(".overlay-input-row__members")?.textContent).toContain("EMA(20,50,144,169,200)");
        expect(row.querySelector(".overlay-input-row__members")?.textContent).toContain("CVD(20)");
      } else {
        expect(row.querySelector(".overlay-input-row__members")?.textContent).toBe(item.members);
      }
      expect(row.querySelector(".overlay-input-row__tag")).toBeNull();
      expect(row.querySelector(".overlay-input-row__state")).toBeNull();
      expect(row.querySelector(".overlay-input-row__note")).toBeNull();
      expect(row.querySelector("details")).toBeNull();
    }
    expect(screen.queryByText("已逐根对照")).toBeNull();
    expect(screen.queryByText("部分对照")).toBeNull();
    expect(screen.queryByText("无对照")).toBeNull();
    expect(screen.queryByText("为什么")).toBeNull();
  });

  it("writes the destination once, with no per-row notes", () => {
    checkState.current = loadedState();
    render(<TechnicalInputsModal {...baseProps} />);

    expect(screen.getByText("5 块")).toBeTruthy();
    expect(screen.getByRole("region", { name: "注入清单" })).toBeTruthy();
    const context = screen.getByRole("group", { name: "本次分析上下文" });
    expect(context.textContent).toContain("分析主周期");
    expect(context.textContent).toContain("1小时");
    expect(context.textContent).toContain("目标周期");
    expect(context.textContent).toContain("4小时");
    expect(context.textContent).toContain("参考周期");
    expect(context.textContent).toContain("4小时 / 1天");
    expect(context.textContent).toContain("指标方案");
    expect(context.textContent).toContain("流派预设 · 均衡全景（8 项）");
    expect(context.textContent).toContain("注入块");
    expect(screen.getByRole("dialog").querySelectorAll(".overlay-input-groups")).toHaveLength(1);
    const groups = [...screen.getByRole("dialog").querySelectorAll(".overlay-input-group")];
    expect(groups.map((group) => group.querySelector(".overlay-input-group__head strong")?.textContent)).toEqual([
      "结构与关键位",
      "趋势与位置",
      "动量与背离",
      "形态",
    ]);
    expect(groups.map((group) => group.querySelector(".overlay-input-group__meta")?.textContent)).toEqual([
      "仅技术面 · 2 块",
      "仅技术面 · 1 块",
      "仅技术面 · 1 块",
      "全部角色 · 1 块",
    ]);
    expect(screen.getByRole("dialog").querySelector(".overlay-input-row__audience")).toBeNull();
    // 页签已经写着「注入清单」，面板里不再重复一个同名标题。
    expect(screen.getByRole("dialog").querySelector(".overlay-section__head")).toBeNull();
    expect(screen.getByRole("dialog").textContent).not.toContain("转换线与基准线逐根对照");
    expect(screen.getByRole("dialog").textContent).not.toContain("详见「客观背景」");
  });

  it("keeps the list complete and always exposes the check tab", () => {
    // 清单不依赖核对能力；指标检查没有开关，页签打开时直接取数。
    checkState.current = { data: null, isLoading: false, error: null, errorRetryable: false, retry: vi.fn() };
    const { rerender } = render(<TechnicalInputsModal {...baseProps} />);

    expect(screen.getAllByTestId(/^input-row-/)).toHaveLength(TECHNICAL_INPUT_ITEMS.length);
    expect(screen.getByText("激活技术指标")).toBeTruthy();
    expect(screen.queryByText("对照未启用")).toBeNull();

    openTab("数据核对");
    expect(screen.getByText("检查对象 BTCUSDT · 1小时 · 流派预设 · 均衡全景")).toBeTruthy();
    expect(screen.queryByText(/指标检查未启用/)).toBeNull();
    expect(screen.queryByText(/这次没读到网关的能力/)).toBeNull();

    // 这一次还没读到（加载中）：表体给一句加载中。
    checkState.current = { data: null, isLoading: true, error: null, errorRetryable: false, retry: vi.fn() };
    rerender(<TechnicalInputsModal {...baseProps} />);
    expect(screen.getByText("加载中…")).toBeTruthy();
  });

  it("keeps the modal to one concern at a time, with facts read-only", () => {
    checkState.current = loadedState();
    factsState.current = {
      lanes: new Map([
        [
          "1h",
          {
            timeframe: "1h",
            asOf: null,
            dataSource: "live",
            levels: [],
            unavailableLevels: [],
            signals: [],
          },
        ],
      ]),
      unavailable: [],
      loading: false,
      error: null,
    };
    render(<TechnicalInputsModal {...baseProps} />);

    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(screen.getByRole("region", { name: "注入清单" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "客观背景" })).toBeNull();

    openTab("客观背景");
    expect(screen.getByRole("region", { name: "客观背景" })).toBeTruthy();
    expect(screen.getByText(/当前读数；分析运行时会重新取快照/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "1小时 · 主" })).toBeTruthy();
    // 4 小时既是参考周期又是目标周期：目标周期的身份优先显示，免得同一档出现两种说法。
    expect(screen.getByRole("button", { name: "4小时 · 目标" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "1天 · 参考" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "钉住" })).toBeNull();
    expect(screen.queryByRole("button", { name: "定位" })).toBeNull();
  });

  it("renders the check target next to the check section, not on the whole surface", () => {
    checkState.current = loadedState();
    render(<TechnicalInputsModal {...baseProps} />);
    openTab("数据核对");

    expect(screen.getByText(/检查对象 BTCUSDT · 1小时/)).toBeTruthy();
    expect(screen.getByText(/流派预设 · 均衡全景/)).toBeTruthy();
  });

  it("reflects school presets, custom indicators, and zero-indicator naked K mode dynamically", () => {
    checkState.current = loadedState();
    const { rerender } = render(
      <TechnicalInputsModal {...baseProps} indicatorMode="preset" indicatorPreset="orderflow_pa" />,
    );
    expect(screen.getByText("流派预设 · 量价裸K（4 项）")).toBeTruthy();
    expect(screen.getByTestId("input-row-indicator_readings").textContent).toContain("OBV(30)");

    rerender(
      <TechnicalInputsModal
        {...baseProps}
        indicatorMode="custom"
        customIndicators={[{ type: "kc", params: [20, 1.5] }]}
      />,
    );
    expect(screen.getByText("自定义方案（1 项）")).toBeTruthy();
    expect(screen.getByTestId("input-row-indicator_readings").textContent).toContain("KC(20,1.5)");

    rerender(<TechnicalInputsModal {...baseProps} indicatorMode="custom" customIndicators={[]} />);
    expect(screen.getByText("自定义方案（0 项）")).toBeTruthy();
    expect(screen.getByTestId("input-row-indicator_readings").textContent).toContain("纯裸 K");
  });
});

describe("analysis timeframe modal", () => {
  it("disables timeframe selection buttons while an analysis run is active", () => {
    const onAnalysisTimeframeChange = vi.fn();
    render(
      <AnalysisTimeframeModal
        analysisTimeframe="1h"
        disabled={true}
        onAnalysisTimeframeChange={onAnalysisTimeframeChange}
        onOpenChange={vi.fn()}
        open={true}
      />,
    );

    const option4h = screen.getByTestId("analysis-timeframe-option-4h") as HTMLButtonElement;
    expect(option4h.disabled).toBe(true);
    fireEvent.click(option4h);
    expect(onAnalysisTimeframeChange).not.toHaveBeenCalled();
  });
});
