import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceAnalysisWorkbench } from "./WorkspaceAnalysisWorkbench";
import { readinessFor } from "./symbol-readiness-test-helper";
import type { RuntimeEventResponse, TaskResponse } from "@/ui/domains/workspace/task-client";
import { makePositionGroup } from "./trading-profile-test-fixture";
import { workbenchProps } from "./workspace-analysis-workbench-test-helper";

function runningTask(): TaskResponse {
  return {
    task_id: "t1",
    symbol: "BTCUSDT",
    output_language: "zh-CN",
    status: "running",
    workflow_snapshot: {
      core_steps: ["technical", "sentiment", "debate"],
      role_profile_id: "long_short_split",
      debate_rounds: 1,
      include_evaluator: true,
    },
    active_stage: "long_round_1",
    stage_progress: {
      completed_stages: 4,
      total_stages: 8,
      current_index: 4,
      current_label: "long_round_1",
      current_note: "多头第一轮论证中",
      current_elapsed_ms: 1000,
      last_completed_label: "sentiment",
      completed_labels: ["data_gathering", "technical_facts", "technical", "sentiment"],
      degraded_labels: [],
      active_labels: [],
      current_started_at: null,
    },
    report_id: null,
    error: null,
    created_at: "2026-08-13T00:00:00Z",
    updated_at: "2026-08-13T00:01:00Z",
    queued_at: null,
    started_at: "2026-08-13T00:00:00Z",
    finished_at: null,
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 4,
    estimated_wait_seconds: null,
    risk_per_trade: null,
  };
}

describe("WorkspaceAnalysisWorkbench", () => {
  it("says the task state is still being confirmed instead of 待启动", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({ readiness: readinessFor({ seed: null, taskConfirmed: false }) })}
      />,
    );

    // `task === null` 同时意味着"还没问过"与"问过了，没有进行中的分析"，
    // 而只有后者撑得起「待启动」。
    expect(screen.getByText("正在确认任务状态…")).toBeTruthy();
    expect(screen.queryByText("待启动")).toBeNull();
  });

  it("keeps 开始分析 unclickable while the task state is still being confirmed", () => {
    // 「正在确认任务状态…」与"这个按钮现在点了有用"不能同时成立：未知期间点了会撞网关的 409。
    const unknown = render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          readiness: readinessFor({
            seed: null,
            taskConfirmed: false,
            detailSymbol: "BTCUSDT",
            detailDataSource: "live",
          }),
        })}
      />,
    );
    expect((unknown.getByText("开始分析").closest("button") as HTMLButtonElement).disabled).toBe(true);
    // 顶部状态说了"还在确认"；按钮旁不再重复同一句默认占位。
    expect(unknown.getByText("正在确认任务状态…")).toBeTruthy();
    expect(unknown.queryByText("正在确认任务状态，确认后即可启动分析")).toBeNull();
    unknown.unmount();

    // 反方向对照：确认过、行情就绪、没有任务在跑 ⇒ 仍可点。
    const confirmed = render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);
    expect((confirmed.getByText("开始分析").closest("button") as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps configuration visible while explaining why analysis cannot start", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          readiness: readinessFor({ taskConfirmed: false, taskProbeNotice: "无法同步任务状态。" }),
        })}
      />,
    );

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("heading", { name: "BTCUSDT 分析" })).toBeTruthy();
    // 探测没答上来时这一对才是真的组合：灰态提示 + "还在确认"，不是「待启动」。
    expect(screen.getByText("正在确认任务状态…")).toBeTruthy();
    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toContain("无法同步任务状态。");
    // 空态**不再写**"未配置"/"未引用"（那是一句没有信息的话），但入口必须还在——
    // 分析不可用时仍要能找到「本次分析」和「选择参考报告」这两件事。
    expect(screen.getByText("本次分析")).toBeTruthy();
    expect(screen.getByText("选择")).toBeTruthy();
    expect(screen.queryByText("未配置")).toBeNull();
    expect(screen.queryByText("未引用")).toBeNull();
  });

  it("keeps the running task's sync warning visible", () => {
    render(
      <WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask(), taskPollNotice: "无法同步任务状态。" })} />,
    );

    // 轮询失败发生在任务运行中：它不能因为 taskConfirmed 为 true 或 running 为 true 而消失。
    expect(screen.getByText("无法同步任务状态。")).toBeTruthy();
  });

  it("says the reference report could not be read, right where it was chosen", () => {
    // 引用报告的详情读失败完全无声（选完等于什么都没发生）。
    // 落点就在「本次参考的历史报告」那一行——动作在这儿，出路（重试 / 更换）也在这儿。
    const onRetryReference = vi.fn();
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ referenceError: "网关暂时不可用", onRetryReference })} />);

    const line = screen.getByTestId("reference-report-error");
    expect(line.textContent).toContain("本次参考的历史报告没读到：网关暂时不可用");
    fireEvent.click(within(line).getByRole("button", { name: "重试" }));
    expect(onRetryReference).toHaveBeenCalledTimes(1);
    // 这一行与「本次参考的历史报告」同一块：入口还在，用户可以直接换一份。
    expect(screen.getByText("本次参考的历史报告")).toBeTruthy();
    expect(screen.getByRole("button", { name: "选择" })).toBeTruthy();
  });

  it("opens the reference picker without pretending to be a toggle", () => {
    // 入口是打开弹窗的动作，不是开关；有没有参考由上一行文本承担，不再用 aria-pressed。
    const { rerender } = render(<WorkspaceAnalysisWorkbench {...workbenchProps({})} />);
    const choose = screen.getByRole("button", { name: "选择" });
    expect(choose.getAttribute("aria-haspopup")).toBe("dialog");
    expect(choose.getAttribute("aria-pressed")).toBeNull();

    rerender(<WorkspaceAnalysisWorkbench {...workbenchProps({ reference: { symbol: "ETHUSDT" } })} />);
    const change = screen.getByRole("button", { name: "更换" });
    expect(change.getAttribute("aria-haspopup")).toBe("dialog");
    expect(change.getAttribute("aria-pressed")).toBeNull();
  });

  it("does not reserve a feedback slot or render an alert when idle", () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({})} />);

    // 动作错误现在由全局通知承担；工作台顶部不再留空槽。
    expect(screen.queryByTestId("workbench-feedback-slot")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "开始分析" })).toBeTruthy();
  });

  it("keeps one entry in the period row and no readout text", () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "4h" })} />);

    // 行上只留入口：口径与证据集都进「更多」那张浮层，不在行上截断成省略号。
    expect(screen.queryByText(/参考周期：/)).toBeNull();
    expect(screen.queryByText(/目标周期：/)).toBeNull();
    const timeframeGroup = screen.getByTestId("analysis-timeframe-group");
    const dialogTriggers = within(timeframeGroup)
      .queryAllByRole("button")
      .filter((button) => button.getAttribute("aria-haspopup") === "dialog");
    expect(dialogTriggers.length).toBe(1);
  });

  it("renders the stage step bar and live event stream while a task is running", () => {
    const task = runningTask();
    const taskEvents = [
      {
        seq: 1,
        event_type: "stage_started",
        task_id: "t1",
        session_id: "s1",
        created_at: "2026-08-13T00:00:00Z",
        payload: { stage_id: "data_gathering" },
      },
      {
        seq: 2,
        event_type: "stage_completed",
        task_id: "t1",
        session_id: "s1",
        created_at: "2026-08-13T00:01:00Z",
        payload: { stage_id: "technical" },
      },
    ];
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task, taskEvents })} />);

    // 步骤条：已完成/当前/待定状态（语义：<ol role=list> 的 listitem，状态由 `data-state` 表达）
    const stepsList = screen.getByRole("list", { name: "分析阶段" });
    const steps = within(stepsList).getAllByRole("listitem");
    expect(steps.length).toBe(7); // data_gathering..final_report + evaluator
    const done = steps.find((step) => step.getAttribute("data-state") === "done");
    const active = steps.find((step) => step.getAttribute("data-state") === "active");
    expect(done?.textContent).toBe("拉取市场快照");
    expect(active?.textContent).toBe("多空辩论");
    expect(active?.getAttribute("aria-current")).toBe("step");
    // 当前阶段详情（中文映射；状态行也会展示同一中文）
    expect(screen.getAllByText("第1轮多头论证").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("多头第一轮论证中")).toBeTruthy();
    expect(screen.getByText("最近完成：市场情绪分析")).toBeTruthy();
    // 事件流
    expect(screen.getByText("过程事件 · 2 条")).toBeTruthy();
    expect(screen.getAllByText("技术面分析").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("完成")).toBeTruthy();
  });

  it("renders the backfill bar account in the event stream ", () => {
    const task = runningTask();
    const taskEvents = [
      {
        seq: 1,
        event_type: "stage_progress",
        task_id: "t1",
        session_id: "s1",
        created_at: "2026-08-13T00:00:00Z",
        payload: {
          stage_id: "data_gathering",
          note: "market_backfill",
          backfill_detail: "分析窗口 600 根，缺 112 根，补回 112 根",
        },
      },
    ];
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task, taskEvents })} />);

    // 过程事件里的那句账：原样渲染网关给的 `backfill_detail`，不经过 note 枚举映射。
    expect(screen.getByText("分析窗口 600 根，缺 112 根，补回 112 根")).toBeTruthy();
  });

  it("shows an empty event hint when the running task has no events yet", () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask(), taskEvents: [] })} />);

    expect(screen.getByText("暂无过程事件")).toBeTruthy();
  });
});

describe("WorkspaceAnalysisWorkbench 分析周期格（常显）", () => {
  it("keeps all six analysis periods on the row, without opening anything", () => {
    // 收进浮层曾让"换周期"从一次点击变成两次。周期是这一格里最高频的动作，
    // 所以它必须常显——图表头部（WorkspacePage）对同一组周期一直也是这么做的。
    // 格名与「更多」浮层同名：这一格不再叫「分析设置」。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    expect(screen.getByText("分析周期")).toBeTruthy();
    for (const id of ["15m", "30m", "1h", "4h", "1d", "1w"]) {
      expect(screen.getByTestId(`analysis-timeframe-${id}`)).toBeTruthy();
    }
  });

  it("shows which timeframe is selected", () => {
    // 选项常显之后"选中了哪个"完全由按钮自己的 `aria-pressed` 表达——两侧共用同一套
    // solid/ghost 语言（AGENTS.md §4「选中只有一套语言」）。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "4h" })} />);

    expect(screen.getByTestId("analysis-timeframe-4h").getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByTestId("analysis-timeframe-1h").getAttribute("aria-pressed")).toBe("false");
  });

  it("reports the chosen timeframe upward", () => {
    const onAnalysisTimeframeChange = vi.fn();
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ onAnalysisTimeframeChange })} />);

    fireEvent.click(screen.getByTestId("analysis-timeframe-4h"));

    expect(onAnalysisTimeframeChange).toHaveBeenCalledWith("4h");
  });

  it("disables the period row while the task is running", () => {
    // 运行中按钮全部禁用：留着一个点了没反应的控件，就是界面在承诺它做不到的事。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask() })} />);

    expect((screen.getByTestId("analysis-timeframe-4h") as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId("analysis-timeframe-more") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("分析周期：11 个周期与推导出的证据集", () => {
  it("keeps six primary periods inline and puts the other five behind 更多", () => {
    // 行内那 6 个是**有意的形状**（两行×3，源码契约钉着），所以低频档只能进浮层——
    // 但"能选的周期"仍是全部 11 个。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    const choices = screen.getByRole("group", { name: "分析周期" });
    expect(within(choices).getAllByRole("button").length).toBe(6);
    for (const id of ["2h", "6h", "8h", "12h", "3d"]) {
      expect(screen.queryByTestId(`analysis-timeframe-${id}`)).toBeNull();
    }
  });

  it("holds the eleven periods and the derived readings in one popover", async () => {
    // 一个入口、一处可看：11 个周期都在这里；参考集与目标周期是推导值，只以一行只读文字列出。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    expect(within(catalog).getByText("主周期")).toBeTruthy();
    for (const id of ["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"]) {
      expect(within(catalog).getByTestId(`analysis-timeframe-option-${id}`)).toBeTruthy();
    }
    // 1 小时的默认：TP2 读 4 小时，参考 4 小时 / 15 分（两行都来自默认表，不是用户选的）。
    expect(within(catalog).getByText(/TP2 读 4小时/)).toBeTruthy();
    expect(within(catalog).getByText(/参考 4小时 \/ 15分/)).toBeTruthy();
    expect(within(catalog).queryAllByTestId(/^reference-timeframe-option-/)).toHaveLength(0);
    expect(within(catalog).queryAllByTestId(/^objective-timeframe-option-/)).toHaveLength(0);
  });

  it("lets any of the eleven periods be picked from the popover without changing the inline shape", async () => {
    const onAnalysisTimeframeChange = vi.fn();
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ onAnalysisTimeframeChange })} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    fireEvent.click(within(catalog).getByTestId("analysis-timeframe-option-2h"));

    expect(onAnalysisTimeframeChange).toHaveBeenCalledWith("2h");
    // 选完之后人还在原地（换周期是父层的状态；浮层不因为一次点击就关掉）。
    expect(within(catalog).getByTestId("analysis-timeframe-option-1w")).toBeTruthy();
  });

  it("shows a non-primary current period on the 更多 button", () => {
    // 选了 2小时 之后，行内那 6 个按钮里没有一个是"当前"——这一格的选中状态就看不见了。
    // 「更多」替它显示出来（它本来就是那张列了全部 11 个周期的浮层的入口）。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "2h" })} />);

    const more = screen.getByTestId("analysis-timeframe-more");
    expect(more.textContent).toBe("2小时");
    expect(more.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByTestId("analysis-timeframe-1h").getAttribute("aria-pressed")).toBe("false");
  });
});

describe("数据不够不占界面（分析自己会补）", () => {
  it("says nothing about data readiness and offers no fill action", () => {
    // 库够不够由网关在**执行路径**里解决（`ensure_analysis_window`）：缺的那段它自己取，
    // 上游历史不够时分析照跑、报告里说明。界面因此既没有「数据就绪」那一行，
    // 也没有「补齐」按钮——留一个按了没必要的按钮，就是界面在替一个已自动完成的动作要一次点击。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    expect(screen.queryByText("数据就绪")).toBeNull();
    expect(screen.queryByRole("button", { name: "补齐" })).toBeNull();
    expect(screen.queryByRole("button", { name: "重试" })).toBeNull();
  });
});

describe("失败文案", () => {
  it("points at a surface the user can actually open", () => {
    // 失败只有原话一层，所以文案只能指向
    // 真正可能的原因与**真实存在的入口**：模型设置在「模型设置」，行情/网络证据在「数据」。
    // 旧文案写的"网络设置"哪儿也没有，照着它找只会更迷路。
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: { ...runningTask(), status: "failed" } })} />);

    expect(screen.getByText("分析失败，请检查「模型设置」与「数据」。")).toBeTruthy();
  });

  it("surfaces task.error honestly and preserves stage progress without a cancel button on failed tasks", () => {
    const failedTask: TaskResponse = {
      ...runningTask(),
      status: "failed",
      active_stage: null,
      finished_at: "2026-08-13T00:02:00Z",
      error: "task execution failed: RuntimeError: FinalReporter stage failed",
    };
    const taskEvents = [
      {
        seq: 1,
        event_type: "stage_failed",
        task_id: "t1",
        session_id: "s1",
        created_at: "2026-08-13T00:02:00Z",
        payload: { stage_id: "final_report", reason: "provider_parse_failure" },
      },
    ];
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: failedTask, taskEvents })} />);

    expect(screen.getByTestId("analysis-task-error").textContent).toContain("FinalReporter stage failed");
    expect(screen.getByRole("list", { name: "分析阶段" })).toBeTruthy();
    expect(screen.getByText("过程事件 · 1 条")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "取消" })).toBeNull();
  });

  it("auto-closes the timeframe modal when a task starts running", async () => {
    const { rerender } = render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);
    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    expect(await screen.findByRole("dialog", { name: "分析周期" })).toBeTruthy();

    rerender(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask() })} />);
    expect(screen.queryByRole("dialog", { name: "分析周期" })).toBeNull();
  });
});

describe("本次分析卡片里的技术输入入口", () => {
  it("mounts one entry, always, and it opens the technical inputs surface", () => {
    //  /：它是"这次送进去了什么"的唯一入口，常挂在「本次分析」卡片头上；
    // 分析步骤 chip 已删（方法固定为完整管线），卡片不再有"按能力挂载"或
    // 「已启用补充指标 N 项」那种读数（没有选择可读了）。
    const onOpenTechnicalInputs = vi.fn();
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ onOpenTechnicalInputs })} />);

    expect(screen.queryByRole("button", { name: "指标菜单" })).toBeNull();
    expect(screen.queryByRole("button", { name: "指标检查" })).toBeNull();
    expect(screen.queryByText(/补充指标 \d+ 项/)).toBeNull();
    // 分析步骤不再是可点的 chip：完整管线固定，方法不在界面上被重选。
    expect(screen.queryByRole("button", { name: "多空辩论" })).toBeNull();
    expect(screen.queryByRole("button", { name: "裁决" })).toBeNull();

    // 入口在「本次分析」这张卡里，不在工作台头部：位置本身就是这一轮的要求，
    // 所以按 region 收窄来断言，避免它以后被搬回头部时测试仍然绿。
    const runSection = screen.getByRole("region", { name: "本次分析" });
    expect(within(runSection).getAllByRole("button", { name: "技术输入" })).toHaveLength(1);
    within(runSection).getByRole("button", { name: "技术输入" }).click();
    expect(onOpenTechnicalInputs).toHaveBeenCalledTimes(1);
  });
});

describe("这一轮修的四句假状态", () => {
  it('过程事件读失败时说"这次没读到"，不说"暂无过程事件"', () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask(), taskEventsUnavailable: true })} />);
    expect(screen.getByText(/过程事件这次没读到/)).toBeTruthy();
    expect(screen.queryByText("暂无过程事件")).toBeNull();
    // 标题那一格也带上这件事（折叠着也读得到）。
    expect(screen.getByText("过程事件 · 这次没读到")).toBeTruthy();
  });

  it('读到了但确实没有事件时仍说"暂无"（两种样子不许合并）', () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: runningTask(), taskEvents: [] })} />);
    expect(screen.getByText("暂无过程事件")).toBeTruthy();
    expect(screen.queryByText(/过程事件这次没读到/)).toBeNull();
  });

  it('不认识的任务状态不被说成"分析失败"', () => {
    const odd = { ...runningTask(), status: "paused" } as unknown as TaskResponse;
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: odd })} />);
    expect(screen.getByText(/状态读不出/)).toBeTruthy();
    expect(screen.queryByText(/分析失败/)).toBeNull();
  });

  it("「N/M 已完成」的 M 数的是折叠后的那几格，不是网关那份没折叠的阶段清单", () => {
    // 网关的 total_stages 把每一轮的 long/short/judge 各算一个（这里给 12），而步骤条把它们折成
    // 「多空辩论」+「裁判综合」。拿 12 当分母，这行分数就永远和上面那排对不上。
    const task = {
      ...runningTask(),
      stage_progress: {
        ...runningTask().stage_progress,
        current_note: null,
        completed_stages: 4,
        total_stages: 12,
      },
    } as TaskResponse;
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task })} />);
    expect(screen.getByText("4/7 已完成")).toBeTruthy();
  });
});

describe("WorkspaceAnalysisWorkbench degraded summary", () => {
  it("splits input degradation from content degradation and shows the reason", () => {
    const degradedTask: TaskResponse = {
      ...runningTask(),
      active_stage: "short_round_1",
      stage_progress: {
        completed_stages: 6,
        total_stages: 11,
        current_index: 6,
        current_label: "short_round_1",
        current_note: null,
        current_elapsed_ms: 1000,
        last_completed_label: "long_round_1",
        completed_labels: ["data_gathering", "technical_facts", "technical", "sentiment", "long_round_1"],
        degraded_labels: ["data_gathering", "short_round_1"],
        active_labels: [],
        current_started_at: null,
      },
    };
    const degradedEvent: RuntimeEventResponse = {
      seq: 1,
      event_type: "stage_degraded",
      task_id: "t1",
      session_id: "s1",
      created_at: "2026-10-22T00:00:30Z",
      payload: {
        stage_id: "short_round_1",
        persona: "Short",
        round: 1,
        reason: "missing_sections",
      },
    };

    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          analysisTimeframe: "1d",
          task: degradedTask,
          taskEvents: [degradedEvent],
        })}
      />,
    );

    expect(screen.getByText("其中 1 步输入降级 · 1 步内容降级")).toBeTruthy();
    expect(screen.getByText("模型未给出分节，已用正文开头回退")).toBeTruthy();
  });
});

describe("分析周期浮层：目标周期只读", () => {
  it("states which level TP2 reads instead of offering a control", async () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "4h" })} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    expect(within(catalog).getByText(/TP2 读 1天/)).toBeTruthy();
    expect(within(catalog).getByText(/参考 1天 \/ 1小时 \/ 15分/)).toBeTruthy();
    expect(within(catalog).queryByText("目标周期")).toBeNull();
    expect(within(catalog).queryAllByTestId(/^objective-timeframe-option-/)).toHaveLength(0);
  });

  it("says 1w only has TP1 instead of inventing an objective", async () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps({ analysisTimeframe: "1w" })} />);

    await act(async () => {
      fireEvent.click(screen.getByTestId("analysis-timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "分析周期" });

    expect(within(catalog).getByText(/仅 TP1/)).toBeTruthy();
    expect(within(catalog).queryByText(/TP2 读/)).toBeNull();
  });
});

describe("WorkspaceAnalysisWorkbench · 本次分析", () => {
  it("shows the per-run capital and risk, prefilled from the saved default", () => {
    render(<WorkspaceAnalysisWorkbench {...workbenchProps()} />);

    expect(screen.getByRole("region", { name: "本次分析" })).toBeTruthy();
    expect((screen.getByLabelText("本次本金") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("本次单笔风险百分数") as HTMLInputElement).value).toBe("5");
    expect(screen.queryByText(/来自设置/)).toBeNull();
    expect(screen.queryByText(/不保存/)).toBeNull();
    expect(screen.queryByText(/都有效才启用/)).toBeNull();
    expect(screen.queryByText("交易偏好")).toBeNull();
    expect(screen.queryByRole("button", { name: /保存交易偏好/ })).toBeNull();
  });

  it("disables start when the entered capital is non-empty but invalid", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "0", state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/本次本金与单笔风险都要是有效数字/)).toBeTruthy();
  });

  it("disables start when the risk is out of range", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "1000", riskPerTrade: "0", state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/本次本金与单笔风险都要是有效数字/)).toBeTruthy();
  });

  it("says the default risk was not read without blocking this run", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ riskDefaultMissing: true }),
        })}
      />,
    );

    expect(screen.getByText(/默认风险这次没读到/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("blocks start with a risk-specific alert when capital is empty and risk is invalid", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          position: makePositionGroup({ accountCapital: "", riskPerTrade: "0", riskNumber: null, state: "invalid" }),
        })}
      />,
    );

    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("本次单笔风险需为 0–100 之间的有效数字。");
  });

  it("strips emphasis markers and displays 3-state ruling summary on the selected reference report", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          reference: {
            report_id: "rpt_ref",
            task_id: "t_ref",
            symbol: "BTCUSDT",
            status: "completed",
            output_language: "zh-CN",
            created_at: "2026-11-28T09:00:00Z",
            updated_at: "2026-11-28T09:00:00Z",
            ruling_state: "resting_watch",
            summary: {
              direction: "neutral",
              confidence: "50%",
              primary_timeframe: "1d",
              thesis: "反弹未进入**61074.86-62206.90**供应带前，--空头结构--谈不上被破坏。",
            },
            execution_plans: {
              selected_direction: "neutral",
              ruling_state: "resting_watch",
              resting_plan_id: "short_range",
              candidates: [
                {
                  plan_id: "short_range",
                  direction: "short",
                  setup: "range_reversion",
                  entry_zone: "73012.49 - 76168.80",
                  entry_price_hint: "73012.49",
                  status: "watch_only",
                  grade: "C",
                  targets: ["61956.30"],
                },
              ],
            },
          },
        })}
      />,
    );

    const summary = screen.getByTestId("reference-report-summary");
    expect(summary.textContent).toContain("1天 · 观察 · 50% · 右侧挂单观察 · 区间回踩");
    expect(summary.textContent).toContain("反弹未进入61074.86-62206.90供应带前，空头结构谈不上被破坏。");
    expect(summary.textContent).not.toContain("**");
    expect(summary.textContent).not.toContain("--空头结构--");
  });

  it("announces parallel wave stages together and keeps completed report cards out of the analysis tab", () => {
    const waveTask: TaskResponse = {
      task_id: "t_wave",
      symbol: "BTCUSDT",
      output_language: "zh-CN",
      status: "running",
      workflow_snapshot: {
        core_steps: ["technical", "sentiment", "debate"],
        role_profile_id: "long_short_split",
        debate_rounds: 1,
        include_evaluator: true,
      },
      active_stage: "sentiment",
      stage_progress: {
        completed_stages: 2,
        total_stages: 8,
        current_index: 4,
        current_label: "sentiment",
        active_labels: ["technical", "sentiment"],
        current_note: null,
        current_elapsed_ms: 500,
        last_completed_label: "technical_facts",
        completed_labels: ["data_gathering", "technical_facts"],
        degraded_labels: [],
        current_started_at: null,
      },
      report_id: null,
      error: null,
      created_at: "2026-11-28T10:00:00Z",
      updated_at: "2026-11-28T10:00:10Z",
      queued_at: null,
      started_at: "2026-11-28T10:00:00Z",
      finished_at: null,
      cancel_requested_at: null,
      restart_count: 0,
      queue_position: null,
      queue_capacity: 1,
      estimated_wait_seconds: null,
      risk_per_trade: null,
    };
    const { rerender } = render(<WorkspaceAnalysisWorkbench {...workbenchProps({ task: waveTask })} />);

    expect(screen.getByText("技术面分析 · 市场情绪分析")).toBeTruthy();
    const activeSteps = within(screen.getByRole("list", { name: "分析阶段" }))
      .getAllByRole("listitem")
      .filter((item) => item.getAttribute("data-state") === "active");
    expect(activeSteps.map((item) => item.textContent)).toEqual(["技术面分析", "市场情绪分析"]);

    rerender(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          task: {
            ...waveTask,
            status: "completed",
            active_stage: null,
            report_id: "rpt_done",
            finished_at: "2026-11-28T10:01:00Z",
            stage_progress: { ...waveTask.stage_progress, active_labels: [], current_label: null },
          },
        })}
      />,
    );

    expect(screen.queryByTestId("analysis-completed-card")).toBeNull();
    expect(screen.queryByText(/最新完成报告/)).toBeNull();
  });

  it("switches between school presets and opens the decoupled custom indicator scheme modal", async () => {
    const onIndicatorModeChange = vi.fn();
    const onIndicatorPresetChange = vi.fn();
    const onCustomIndicatorsChange = vi.fn();
    const { rerender } = render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "preset",
          indicatorPreset: "balanced",
          onIndicatorModeChange,
          onIndicatorPresetChange,
          onCustomIndicatorsChange,
        })}
      />,
    );

    expect(screen.getByTestId("analysis-preset-balanced").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByTestId("analysis-preset-trend_breakout"));
    expect(onIndicatorPresetChange).toHaveBeenCalledWith("trend_breakout");

    fireEvent.click(screen.getByRole("radio", { name: "自定义方案" }));
    expect(onIndicatorModeChange).toHaveBeenCalledWith("custom");

    rerender(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "custom",
          customIndicators: [{ type: "vwap", params: [20, 2] }],
          indicatorInstances: [
            { id: "c1", type: "boll", params: [20, 2] },
            { id: "c2", type: "rsi", params: [14] },
          ],
          onCustomIndicatorsChange,
        })}
      />,
    );

    expect(screen.getByTestId("analysis-indicator-summary").textContent).toContain("已配置 1 项：VWAP(20,2)");
    fireEvent.click(screen.getByTestId("open-custom-indicators"));
    const modal = await screen.findByTestId("analysis-custom-indicators-modal");
    fireEvent.click(within(modal).getByRole("button", { name: "移除 VWAP(20,2)" }));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([]);
    fireEvent.click(within(modal).getByTestId("import-chart-indicators"));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([
      { type: "boll", params: [20, 2] },
      { type: "rsi", params: [14] },
    ]);
    fireEvent.click(within(modal).getByTestId("clear-custom-indicators"));
    expect(onCustomIndicatorsChange).toHaveBeenCalledWith([]);
  });

  it("keeps both indicator scheme layers mounted so mode switches keep the reserved height", () => {
    const { container, rerender } = render(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "preset",
          indicatorPreset: "balanced",
          onIndicatorModeChange: vi.fn(),
          onIndicatorPresetChange: vi.fn(),
          onCustomIndicatorsChange: vi.fn(),
        })}
      />,
    );

    const layers = () => [...container.querySelectorAll<HTMLElement>(".analysis-indicator-scheme")];
    expect(layers()).toHaveLength(2);
    expect(layers()[0]?.classList.contains("is-active")).toBe(true);
    expect(layers()[0]?.getAttribute("aria-hidden")).toBeNull();
    expect(layers()[1]?.classList.contains("is-active")).toBe(false);
    expect(layers()[1]?.getAttribute("aria-hidden")).toBe("true");
    expect(layers()[1]?.hasAttribute("inert")).toBe(true);

    rerender(
      <WorkspaceAnalysisWorkbench
        {...workbenchProps({
          indicatorMode: "custom",
          customIndicators: [],
          onIndicatorModeChange: vi.fn(),
          onIndicatorPresetChange: vi.fn(),
          onCustomIndicatorsChange: vi.fn(),
        })}
      />,
    );

    expect(layers()[0]?.classList.contains("is-active")).toBe(false);
    expect(layers()[0]?.getAttribute("aria-hidden")).toBe("true");
    expect(layers()[0]?.hasAttribute("inert")).toBe(true);
    expect(layers()[1]?.classList.contains("is-active")).toBe(true);
    expect(layers()[1]?.getAttribute("aria-hidden")).toBeNull();
    expect(layers()[1]?.hasAttribute("inert")).toBe(false);
  });
});
