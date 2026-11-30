import { act, fireEvent, renderHook, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { NotificationTestWrapper } from "@/ui/notifications/notification-test-wrapper";
import {
  clientActions as actions,
  marketDataActions as marketData,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

// 只替换覆盖检查：打开浮层会真的去查一次，不 mock 的话 jsdom 里会发真实请求。
vi.mock("./market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./market-data-client")>()),
  ...(await import("./settings-page-test-harness")).marketDataActions,
}));

import { SettingsPage } from "./SettingsPage";
import { formatTimestampOrDash as formatTimestamp } from "@/ui/lib/presentation";
import { makeSettings } from "./settings-response-test-helper";
import { useSettingsPageController } from "./use-settings-page-controller";
import { useSettingsPageData } from "./use-settings-page-data";
import type { SettingsDataResponse } from "./settings-client";

type SettingsData = SettingsDataResponse;

describe("SettingsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("renders the merged model card with one key and one thinking level per chain", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    expect(screen.queryByText("唯一 LLM 运行时")).toBeNull();
    expect(screen.getByText("分析模型")).not.toBeNull();
    expect(screen.getAllByText("会话模型").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("DeepSeek API 密钥")).not.toBeNull();
    expect(screen.getByLabelText("DeepSeek 接口地址")).not.toBeNull();
    expect(screen.queryByText("接口地址（高级）")).toBeNull();
    expect(screen.queryByText("仅用于兼容代理或本地网关。")).toBeNull();
    expect(screen.getByRole("combobox", { name: "分析模型思考等级" })).not.toBeNull();
    expect(screen.getByRole("combobox", { name: "会话模型思考等级" })).not.toBeNull();
    expect(screen.queryByLabelText("DeepSeek 最大输出")).toBeNull();
    expect(screen.queryByLabelText("DeepSeek 采样温度")).toBeNull();
    expect(screen.queryByLabelText("DeepSeek Top P 采样")).toBeNull();
    expect(screen.queryByLabelText("DeepSeek 思考模式")).toBeNull();
    expect(screen.queryByLabelText("DeepSeek 推理强度")).toBeNull();
    expect(screen.queryByText("上下文 1M；最大输出固定 256K，不再单独设置。")).toBeNull();
    expect(screen.queryByText(/关闭 = 不开启思考/)).toBeNull();
    expect(screen.getByRole("button", { name: "测试连接" })).not.toBeNull();
    expect(screen.getByRole("button", { name: "刷新模型" })).not.toBeNull();
    expect(screen.getByRole("button", { name: "清除密钥" })).not.toBeNull();
    expect(screen.queryByText("连接与授权")).toBeNull();
    expect(screen.queryByText("所有角色共用此配置")).toBeNull();
  });

  it("shows the real last probe time rather than the rarely written persisted timestamp", async () => {
    const settings = makeSettings({ model: { last_checked_at: "2020-01-01T00:00:00Z" } });
    stubCoreActions(settings);
    stubDiagnosticsActions();
    // 心跳探测成功但状态未变时，持久化的 last_checked_at 不会前进；
    // 真实的最近探测时刻只体现在诊断检查的 checked_at 上。
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "ok",
      updated_at: "2026-07-17T00:00:00Z",
      checks: [
        {
          check_id: "deepseek_model",
          status: "ok",
          detail: "probe ok",
          checked_at: "2026-07-17T00:00:00Z",
        },
      ],
    });

    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    await waitFor(() => expect(screen.getByText(new RegExp(formatTimestamp("2026-07-17T00:00:00Z")))).not.toBeNull());
    expect(screen.queryByText(new RegExp(formatTimestamp("2020-01-01T00:00:00Z")))).toBeNull();
  });

  it("does not render the prompt execution mechanism panel inline", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    expect(screen.queryByText("提示词执行机制")).toBeNull();
    expect(screen.queryByText("执行模型")).toBeNull();
    expect(screen.queryByRole("button", { name: "高级设置" })).toBeNull();
  });

  it("opens the prompt execution mechanism dialog on demand", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "查看机制" }));
    expect(await screen.findByRole("dialog", { name: "提示词执行机制" })).not.toBeNull();
  });

  it("probes the current DeepSeek draft via candidate payload without secretly persisting", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.change(screen.getByLabelText("DeepSeek API 密钥"), {
      target: { value: "sk-draft-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));

    await waitFor(() =>
      expect(actions.testModel).toHaveBeenCalledWith(expect.objectContaining({ api_key: "sk-draft-key" })),
    );
    expect(actions.saveSettings).not.toHaveBeenCalled();
    expect((screen.getByLabelText("DeepSeek API 密钥") as HTMLInputElement).value).toBe("sk-draft-key");
    expect(screen.getByRole("button", { name: "保存更改" })).not.toBeNull();
  });

  it("keeps other sections' drafts and model drafts unsaved during model test", async () => {
    stubDiagnosticsActions();
    const onRuntimeSync = vi.fn();
    const { rerender } = render(<SettingsPage activeSection="system" onRuntimeSync={onRuntimeSync} />);
    await screen.findByRole("heading", { name: "系统" });
    fireEvent.change(screen.getByRole("spinbutton", { name: /排队超时（秒）/ }), {
      target: { value: "120" },
    });

    rerender(<SettingsPage activeSection="models" onRuntimeSync={onRuntimeSync} />);
    fireEvent.change(screen.getByLabelText("DeepSeek API 密钥"), {
      target: { value: "sk-draft-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));

    await waitFor(() => expect(actions.testModel).toHaveBeenCalledTimes(1));
    expect(actions.saveSettings).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "保存更改" })).not.toBeNull();
  });

  it("confirms key clearing without persisting the draft key", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });
    // 进入 models 区时已经拉过一次真实探测（probeModel），记下次数以便断言清除后再拉一次。
    await waitFor(() => expect(actions.loadDiagnosticsSummary).toHaveBeenCalled());
    const diagnosticsCallsAfterMount = actions.loadDiagnosticsSummary.mock.calls.length;

    fireEvent.change(screen.getByLabelText("DeepSeek API 密钥"), {
      target: { value: "sk-draft-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "清除密钥" }));

    expect(actions.clearModelKey).not.toHaveBeenCalled();
    expect(await screen.findByRole("dialog", { name: "清除 DeepSeek API 密钥" })).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "确认继续" }));
    await waitFor(() => expect(actions.clearModelKey).toHaveBeenCalledWith());
    expect(actions.saveSettings).not.toHaveBeenCalled();

    // 清除密钥是**动作**——response.runtime 已是权威结论，但胶囊优先读诊断快照，
    // 必须带 probeModel 再拉一次真实探测，否则动作前的旧探测会盖住清除后的结论。
    await waitFor(() => expect(actions.loadDiagnosticsSummary.mock.calls.length).toBe(diagnosticsCallsAfterMount + 1));
    expect(actions.loadDiagnosticsSummary).toHaveBeenLastCalledWith(
      false,
      expect.objectContaining({ probeModel: true }),
    );
  });

  it("keeps an unsaved draft unsaved when the key is cleared", async () => {
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
    actions.clearModelKey.mockResolvedValue({
      message: "DeepSeek API 密钥已清除",
      runtime: { ...settings.model, api_key: null, api_key_present: false },
      available_models: settings.model.available_models,
    });

    const { result } = renderHook(
      () => useSettingsPageController({ activeSection: "models", onRuntimeSync: vi.fn() }),
      { wrapper: NotificationTestWrapper },
    );
    await waitFor(() => expect(result.current.settings).not.toBeNull());
    // 一份只存在于本地的草稿：切提示词语言，不发 PUT。
    act(() => result.current.changeLanguage("en-US"));
    await waitFor(() => expect(result.current.hasUnsavedChanges).toBe(true));

    await act(async () => {
      await result.current.modelAction("clear");
    });

    expect(actions.saveSettings).not.toHaveBeenCalled();
    // 端点只改写网关那侧的 api_key。整份草稿升格成「已保存」基线会让这次编辑从界面上消失
    // ——按钮回到「保存设置」，离开页面就丢，而网关从没收到它。
    expect(result.current.savedSettings?.system.language).toBe("zh-CN");
    expect(result.current.hasUnsavedChanges).toBe(true);
    // 权威结论照样落地：密钥确实清掉了。
    expect(result.current.settings?.model.api_key_present).toBe(false);
  });

  it("restores the system section with guarded runtime settings", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="system" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "系统" });

    const queueTimeout = screen.getByRole("spinbutton", {
      name: /排队超时（秒）/,
    });
    fireEvent.change(queueTimeout, { target: { value: "9999" } });
    expect((queueTimeout as HTMLInputElement).value).toBe("9999");
    fireEvent.blur(queueTimeout);
    // 上界与后端字段契约对齐（`queue_timeout_seconds` 的 `le=3600`），不再比后端小 6 倍。
    expect((queueTimeout as HTMLInputElement).value).toBe("3600");
    expect(screen.getByText(/排队超时（秒）已修正到 3600/)).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "保存更改" }));
    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    expect(actions.saveSettings.mock.calls[0]?.[0].workflow_defaults.queue_timeout_seconds).toBe(3600);
    // 系统分栏不再顺带拉诊断；诊断摘要只服务模型胶囊与诊断分栏。
    expect(actions.loadDiagnosticsSummary).not.toHaveBeenCalled();
  });

  it("shows a retry state when settings fail to load", async () => {
    actions.loadSettings.mockRejectedValueOnce(new Error("offline"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);

    expect(await screen.findByText("设置加载失败")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));
    await screen.findByRole("heading", { name: "DeepSeek" });
    expect(actions.loadSettings).toHaveBeenCalledTimes(2);
  });

  it("ignores a stale settings response after a newer reload succeeds", async () => {
    const base = makeSettings();
    const secondSettings = makeSettings({ model: { model: "new-model" } });

    const onError = vi.fn();
    const onRuntimeSync = vi.fn();
    const { result, unmount } = renderHook(() =>
      useSettingsPageData({
        activeSection: "models",
        onError,
        onRuntimeSync,
      }),
    );
    await waitFor(() => expect(result.current.settings).not.toBeNull());

    let resolveFirst!: (value: SettingsData) => void;
    let resolveSecond!: (value: SettingsData) => void;
    const first = new Promise<SettingsData>((resolve) => {
      resolveFirst = resolve;
    });
    const second = new Promise<SettingsData>((resolve) => {
      resolveSecond = resolve;
    });
    actions.loadSettings
      .mockReset()
      .mockImplementationOnce(() => first)
      .mockImplementationOnce(() => second);

    act(() => {
      void result.current.refresh();
    });
    await waitFor(() => expect(actions.loadSettings).toHaveBeenCalledTimes(1));
    let refreshPromise: Promise<void> | undefined;
    act(() => {
      refreshPromise = result.current.refresh();
    });
    await waitFor(() => expect(actions.loadSettings).toHaveBeenCalledTimes(2));
    await act(async () => {
      resolveSecond(secondSettings);
      await refreshPromise;
    });
    expect(result.current.settings?.model.model).toBe("new-model");

    await act(async () => {
      resolveFirst(base);
    });
    expect(result.current.settings?.model.model).toBe("new-model");
    unmount();
  });

  it("sends only the editable settings blocks on save", async () => {
    stubDiagnosticsActions();
    const onRuntimeSync = vi.fn();
    const { rerender } = render(<SettingsPage activeSection="models" onRuntimeSync={onRuntimeSync} />);
    await screen.findByRole("heading", { name: "DeepSeek" });
    expect(screen.queryByLabelText("提示词语言")).toBeNull();

    rerender(<SettingsPage activeSection="system" onRuntimeSync={onRuntimeSync} />);
    await screen.findByRole("heading", { name: "系统" });
    fireEvent.click(screen.getByText("English"));

    rerender(<SettingsPage activeSection="models" onRuntimeSync={onRuntimeSync} />);
    fireEvent.click(await screen.findByRole("button", { name: "保存更改" }));

    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    const payload = actions.saveSettings.mock.calls[0]?.[0];
    expect(payload.system.language).toBe("en-US");
    // 默认单笔风险也随全量 PUT 送出：全量 PUT 会替换所有可编辑块，漏掉它就会把用户在
    // 设置页改过的默认值静默重置成默认值。
    expect(payload.trading_profile.risk_per_trade_percent).toBe("5");
    // 只读面（角色提示词、运行时事实）**不回写**：模板由网关代码拥有，回传它们只会让后端
    // 多一次"这是不是一次改不动的编辑"的对账（带了不同值会被 422 拒掉）。
    expect(payload).not.toHaveProperty("prompt_templates");
    expect(payload).not.toHaveProperty("capabilities");
    expect(payload).not.toHaveProperty("diagnostics");
  });

  it("shows the role templates read-only, with no editing affordance", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);

    // 渲染成静态块（`pre`），不是可编辑的输入框；也没有"恢复默认"这个在只读面不存在的动作
    // （页头的恢复默认属于整页设置，不在这一节里——所以按节内查询）。
    const body = await screen.findByText("默认技术提示词");
    expect(body.tagName).toBe("PRE");
    expect(screen.queryByRole("textbox", { name: "提示词" })).toBeNull();
    const promptSection = screen.getByRole("heading", { name: "提示词" }).closest("section");
    expect(promptSection).not.toBeNull();
    expect(within(promptSection as HTMLElement).queryByRole("button", { name: "恢复默认" })).toBeNull();
    expect(screen.getByText("提示词住在网关代码里，这里只能查看、不能修改。")).not.toBeNull();
    expect(screen.getByText("会话助手（未联网）")).not.toBeNull();
    expect(screen.getByText("会话助手（联网）")).not.toBeNull();
    fireEvent.click(screen.getByText("会话助手（未联网）"));
    expect((await screen.findByText("默认会话助手未联网提示词")).tagName).toBe("PRE");
  });

  it("opens the logs dialog and loads system logs", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    fireEvent.click(screen.getByRole("button", { name: "查看日志" }));
    await waitFor(() => expect(actions.loadSystemLogs).toHaveBeenCalledWith());
    expect(await screen.findByText("ready")).not.toBeNull();
    expect(await screen.findByRole("dialog", { name: "应用日志" })).not.toBeNull();
    expect((await screen.findByTestId("log-context")).textContent).toContain("field=workflow.debate_rounds");
  });

  it("triggers diagnostics bundle export", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    await waitFor(() => expect(actions.exportDiagnosticsBundle).toHaveBeenCalledWith());
  });

  it("keeps the previous diagnostics visible but names them as stale when a refresh fails", async () => {
    // 旧摘要可以继续挂着（比空白有用），但不许冒充"这次刷新的结果"——
    // 以前这一格只有"有摘要"与"没摘要"两支，刷新失败时旧内容带旧时间戳照常显示。
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });
    expect(await screen.findByText("当前诊断")).not.toBeNull();

    actions.loadDiagnosticsSummary.mockRejectedValueOnce(new Error("network down"));
    fireEvent.click(screen.getByRole("button", { name: "刷新诊断" }));

    expect(await screen.findByText(/这次没刷新成功，显示的是上一次读到的诊断/)).not.toBeNull();
    expect(screen.getByText("当前诊断")).not.toBeNull();
  });

  it("shows the diagnostic card as failed with a retry instead of sticking on loading", async () => {
    actions.loadDiagnosticsSummary.mockRejectedValue(new Error("network down"));
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    expect(await screen.findByText("诊断失败")).not.toBeNull();
    expect(screen.queryByText("加载中")).toBeNull();

    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "ok",
      updated_at: "2026-07-17T00:00:00Z",
      checks: [],
    });
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByText("正常")).not.toBeNull();
  });

  it("lists every diagnostics check with its label, status word and detail ", async () => {
    stubDiagnosticsActions();
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "attention",
      updated_at: "2026-07-17T00:00:00Z",
      checks: [
        {
          check_id: "deepseek_model",
          status: "attention",
          detail: "deepseek:deepseek-flash 缺少 API 密钥",
        },
        { check_id: "upstream_stream", status: "ok", detail: "推送正常（0 秒前收到过帧）" },
      ],
    });
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    // 折叠列表的内容收起时也在文档里（<details>），逐项可查：中文名、状态词、诊断原话。
    expect(screen.getByText("DeepSeek 模型")).not.toBeNull();
    expect(screen.getByText("deepseek:deepseek-flash 缺少 API 密钥")).not.toBeNull();
    expect(screen.getByText("上游推送")).not.toBeNull();
    expect(screen.getByText("推送正常（0 秒前收到过帧）")).not.toBeNull();
    // 摘要行的标签随状态互换（CSS 驱动）：两个文案都必须真实存在。
    expect(screen.getByText("展开逐项状态")).not.toBeNull();
    expect(screen.getByText("收起逐项状态")).not.toBeNull();
    // overall 卡与逐项行说同一套三态词（同一份数据、同一个词）。
    expect(screen.getAllByText("需关注").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("正常")).not.toBeNull();
  });

  it("falls back to the persisted pill when the diagnostics round fails ", async () => {
    // 旧摘要不许冒充当前结论：诊断这轮失败时，胶囊回落持久化 runtime_status，
    // 而不是继续显示上一轮诊断的「已连接」。
    const settings = makeSettings({ model: { runtime_status: "failed" } });
    stubCoreActions(settings);
    stubModelActions(settings);
    actions.loadDiagnosticsSummary
      .mockResolvedValueOnce({
        overall_status: "ok",
        updated_at: "2026-07-17T00:00:00Z",
        checks: [{ check_id: "deepseek_model", status: "ok", detail: "probe ok" }],
      })
      .mockRejectedValueOnce(new Error("network down"));

    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });
    expect(await screen.findByText("已连接")).not.toBeNull();

    // 刷新模型动作后会再拉一次诊断（probeModel）——让那一轮失败。
    fireEvent.click(screen.getByRole("button", { name: "刷新模型" }));

    expect(await screen.findByText("连接失败")).not.toBeNull();
  });

  it("opens the market data dialog from the data area entry", async () => {
    stubDiagnosticsActions();
    marketData.loadMarketDataCoverage.mockResolvedValue([]);
    render(<SettingsPage activeSection="data" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "数据" });

    expect(screen.queryByRole("dialog", { name: "行情数据" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "检查与下载" }));

    expect(await screen.findByRole("dialog", { name: "行情数据" })).not.toBeNull();
    await waitFor(() => expect(marketData.loadMarketDataCoverage).toHaveBeenCalled());
  });

  // 网关以默认值跑起来时，这一页的每一格都长得像"用户配过的值"。不说破就是假护栏。
  it("says the stored settings did not come back instead of passing defaults off as configured", async () => {
    stubCoreActions(makeSettings({ capabilities: { settings_payload_unrecoverable: true } }));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);

    const notice = await screen.findByTestId("settings-payload-unrecoverable");
    // 网关那边是**一段一判**：读不出来的可能只是其中一段，所以这里说"那一段按默认值显示"，
    // 不说"这一页显示的是默认值"——另外几段确实是从库里读回来的。
    expect(notice.textContent).toContain("读不出来的那一段按默认值显示");
    expect(notice.textContent).toContain("没有回写库里那一行");
    // 措辞红线：这条是"读不出"，不是"还没配置"——后者会把用户送去填表，而要做的是别覆盖那一行。
    expect(notice.textContent).not.toContain("未配置");
    expect(notice.getAttribute("role")).toBe("alert");
  });

  it("keeps that notice off when the gateway reports a readable payload", async () => {
    stubCoreActions(makeSettings({ capabilities: { settings_payload_unrecoverable: false } }));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    expect(screen.queryByTestId("settings-payload-unrecoverable")).toBeNull();
  });

  it("keeps that notice off for a gateway that does not report capabilities at all", async () => {
    // beforeEach 的默认夹具不带 `capabilities`：旧网关那一侧的"没被告知"不能渲染成"读不出"。
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    expect(screen.queryByTestId("settings-payload-unrecoverable")).toBeNull();
  });
});
