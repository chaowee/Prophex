import { act, fireEvent, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "@/ui/testing/preload-en-copy";
import { setCurrentUiLanguage, UiLanguageProvider } from "@/ui/lib/i18n/ui-language";
import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { NotificationTestWrapper } from "@/ui/notifications/notification-test-wrapper";
import { expectNoCjk } from "@/ui/testing/i18n-test-helper";
import {
  clientActions as actions,
  marketDataActions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";

vi.mock("@/ui/domains/settings/settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
});

// 只替换覆盖检查与下载控制：打开浮层会真的去查一次，不 mock 的话 jsdom 里会发真实请求。
vi.mock("@/ui/domains/settings/market-data-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/domains/settings/market-data-client")>()),
  ...(await import("./settings-page-test-harness")).marketDataActions,
  startMarketDataDownload: vi.fn(),
  loadMarketDataDownload: vi.fn(),
  cancelMarketDataDownload: vi.fn(),
}));

import * as marketDataClient from "@/ui/domains/settings/market-data-client";
import { SettingsPage } from "./SettingsPage";
import { formatTimestampOrDash as formatTimestamp } from "@/ui/lib/presentation";
import { makeSettings } from "@/ui/domains/settings/settings-response-test-helper";
import { useMarketDataRuntime } from "@/ui/domains/settings/use-market-data-runtime";
import { useSettingsPageController } from "./use-settings-page-controller";
import { useSettingsPageData } from "./use-settings-page-data";
import type { DiagnosticsSummaryResponse, SettingsDataResponse } from "@/ui/domains/settings/settings-client";

type SettingsData = SettingsDataResponse;

function notificationText() {
  return screen
    .queryAllByTestId("notification-card")
    .map((card) => card.textContent ?? "")
    .join(" ");
}

afterEach(() => {
  setCurrentUiLanguage("zh-CN");
});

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
      expect(actions.testModel).toHaveBeenCalledWith(
        expect.objectContaining({ api_key: "sk-draft-key" }),
        expect.objectContaining({ signal: expect.any(AbortSignal) }),
      ),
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

  it("delegates the data area entry to the global market data dialog handler", async () => {
    stubDiagnosticsActions();
    const onOpenMarketData = vi.fn();
    render(<SettingsPage activeSection="data" onOpenMarketData={onOpenMarketData} onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "数据" });

    fireEvent.click(screen.getByRole("button", { name: "检查与下载" }));

    expect(onOpenMarketData).toHaveBeenCalledTimes(1);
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

  it("saves an edited default risk through the full settings payload", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="system" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "系统" });

    const input = screen.getByLabelText(/默认单笔风险/);
    fireEvent.change(input, { target: { value: "2.5" } });
    fireEvent.blur(input);
    fireEvent.click(screen.getByRole("button", { name: /保存更改|保存设置/ }));

    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    expect(actions.saveSettings.mock.calls[0]?.[0].trading_profile.risk_per_trade_percent).toBe("2.5");
  });

  it("surfaces real missing-from-/models alerts for both analysis and chat models", async () => {
    stubCoreActions({
      ...makeSettings({
        model: {
          model: "deepseek-flash",
          available_models: ["deepseek-v4-pro"],
        },
      }),
      chat_model: {
        model: "deepseek-flash",
        thinking_level: "high",
      },
    });
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    const alerts = screen.getAllByRole("alert").map((el) => el.textContent ?? "");
    expect(alerts.some((text) => text.includes("当前分析模型 deepseek-flash 未在 /models 返回"))).toBe(true);
    expect(alerts.some((text) => text.includes("当前会话模型 deepseek-flash 未在 /models 返回"))).toBe(true);
  });
});

describe("SettingsPage · 关于", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("shows the current version expanded and older versions behind a collapsed history toggle", async () => {
    stubDiagnosticsActions();
    const { container } = render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "关于" });
    expect(screen.getByText(/本地优先、开源的 AI 交易分析工作台/)).toBeTruthy();

    await waitFor(() => expect(actions.loadMigrations).toHaveBeenCalled());
    const versionRow = screen.getByText("当前版本").closest(".settings-action-row");
    expect(within(versionRow as HTMLElement).getByText("0.4.3")).toBeTruthy();

    expect(screen.getByText("版本迭代说明")).toBeTruthy();
    expect(screen.getByText("v0.4.3")).toBeTruthy();
    expect(screen.getByText("v0.4.2")).toBeTruthy();
    expect(screen.getByText("v0.4.1")).toBeTruthy();
    expect(screen.getByText("v0.4.0")).toBeTruthy();
    expect(screen.getByText("v0.3.0")).toBeTruthy();
    expect(screen.getByText("v0.2.0")).toBeTruthy();
    expect(screen.getByText("v0.1.0")).toBeTruthy();
    expect(screen.getAllByText("新增功能").length).toBeGreaterThan(0);
    expect(screen.getByText(/多空论证管线/)).toBeTruthy();

    expect(container.querySelector(".settings-release-notes__date")).toBeNull();

    const history = container.querySelector<HTMLDetailsElement>(".settings-release-notes__history");
    expect(history?.open).toBe(false);
    expect(within(history as HTMLElement).getByText("v0.4.2")).toBeTruthy();
    expect(within(history as HTMLElement).getByText("v0.4.1")).toBeTruthy();
    expect(within(history as HTMLElement).getByText("v0.4.0")).toBeTruthy();
    expect(within(history as HTMLElement).getByText("v0.3.0")).toBeTruthy();
    fireEvent.click(within(history as HTMLElement).getByText("历史版本（6）"));
    expect(history?.open).toBe(true);

    expect(screen.queryByRole("button", { name: "保存更改" })).toBeNull();
    expect(screen.queryByRole("button", { name: "保存设置" })).toBeNull();
    expect(screen.queryByRole("button", { name: "恢复全部默认" })).toBeNull();

    const starLink = screen.getByTestId("about-github-star-link") as HTMLAnchorElement;
    expect(starLink.getAttribute("href")).toBe("https://github.com/chaowee/Prophex");
    expect(starLink.getAttribute("target")).toBe("_blank");
    expect(starLink.getAttribute("rel")).toContain("noopener");
    expect(screen.getByRole("link", { name: "问题反馈" }).getAttribute("href")).toBe(
      "https://github.com/chaowee/Prophex/issues",
    );
    expect(screen.getByRole("link", { name: "版本下载" }).getAttribute("href")).toBe(
      "https://github.com/chaowee/Prophex/releases",
    );
  });

  it("renders the three sponsor channels with the verified BEP20 address", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    expect(screen.getByText("你的赞助，会让下一次迭代来得更快。")).toBeTruthy();
    expect(screen.getByText("赞助不影响任何功能，Apache-2.0 许可照旧。")).toBeTruthy();
    expect(screen.getByText("币安 Pay")).toBeTruthy();
    expect(screen.getByText("链上转账：USDT / ETH / BNB / BTC")).toBeTruthy();
    expect(screen.getByText("仅限 BNB Smart Chain (BEP20) 网络，转错网络无法退回。")).toBeTruthy();
    expect(screen.getByText("微信")).toBeTruthy();
    expect(screen.getByText("0x7551820e12420da0ead8b9eb5d1aa6b777f4e721")).toBeTruthy();
  });

  it("copies the on-chain address and says so", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "复制地址" }));

    expect(writeText).toHaveBeenCalledWith("0x7551820e12420da0ead8b9eb5d1aa6b777f4e721");
    await waitFor(() => expect(screen.getByText("已复制")).toBeTruthy());
  });

  it("says the copy failed instead of pretending it worked", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "复制地址" }));

    await waitFor(() => expect(screen.getByText("复制失败")).toBeTruthy());
  });

  it("opens the QR in a lightbox from its card", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "赞助" });

    fireEvent.click(screen.getByRole("button", { name: "币安 Pay 收款码" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "币安 Pay" })).toBeTruthy();
  });

  it("says the version could not be read instead of inventing one", async () => {
    stubDiagnosticsActions();
    actions.loadMigrations.mockRejectedValueOnce(new Error("offline"));
    const { container } = render(<SettingsPage activeSection="about" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "关于" });

    expect(await screen.findByText(/这次没读到版本/)).toBeTruthy();
    const versionRow = screen.getByText("当前版本").closest(".settings-action-row");
    expect(within(versionRow as HTMLElement).queryByText("0.1.0")).toBeNull();
    expect(screen.getByText("v0.1.0")).toBeTruthy();
    expect(container.querySelector(".settings-release-notes__current")).toBeNull();
  });
});

describe("SettingsPage · 数据与下载轮询韧性", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
    marketDataActions.loadMarketDataCoverage.mockResolvedValue([]);
    marketDataActions.loadActiveMarketDataDownload.mockResolvedValue(null);
  });

  it("displays the local state directory, copies it on click, and shows SQLite integrity status in zh-CN", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "ok",
      updated_at: "2026-08-01T00:00:00Z",
      checks: [
        {
          check_id: "database_storage",
          status: "ok",
          detail: "SQLite 业务库读写与完整性自检通过。",
        },
      ],
    });

    render(<SettingsPage activeSection="data" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "数据" });
    await waitFor(() => expect(actions.loadRuntimeStatus).toHaveBeenCalled());

    const stateDirRow = screen.getByText("本机状态目录").closest(".settings-action-row") as HTMLElement;
    expect(stateDirRow.textContent).toContain("D:\\Prophex\\.runtime\\local-state");

    fireEvent.click(within(stateDirRow).getByRole("button", { name: "复制路径" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("D:\\Prophex\\.runtime\\local-state"));
    expect(within(stateDirRow).getByRole("button", { name: "已复制" })).toBeTruthy();

    const integrityRow = screen.getByText("业务库完整性").closest(".settings-action-row") as HTMLElement;
    expect(within(integrityRow).getByText("正常")).toBeTruthy();
  });

  it("renders local state directory and failed SQLite integrity status accurately in English", async () => {
    const enSettings = makeSettings();
    enSettings.system.language = "en-US";
    stubCoreActions(enSettings);
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "fail",
      updated_at: "2026-08-01T00:00:00Z",
      checks: [
        {
          check_id: "database_storage",
          status: "fail",
          detail: "SQLite integrity_check reported corruption.",
        },
      ],
    });

    const { container } = render(
      <UiLanguageProvider initialLanguage="en-US">
        <SettingsPage activeSection="data" onRuntimeSync={vi.fn()} />
      </UiLanguageProvider>,
    );
    await screen.findByRole("heading", { name: "Data" });
    await waitFor(() => expect(actions.loadRuntimeStatus).toHaveBeenCalled());

    expect(screen.getByText("Local state directory")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy path" })).toBeTruthy();
    const integrityRow = screen.getByText("Business database integrity").closest(".settings-action-row") as HTMLElement;
    expect(within(integrityRow).getByText("Issue detected")).toBeTruthy();
    expect(integrityRow.textContent).toContain("SQLite integrity_check reported corruption.");
    expectNoCjk(container);
  });

  it("keeps polling a running market data download across a transient network error until completion", async () => {
    vi.useFakeTimers();
    try {
      marketDataActions.loadMarketDataCoverage.mockResolvedValue([
        {
          symbol: "BTCUSDT",
          file_bytes: 1024,
          timeframes: [
            {
              timeframe: "1h",
              covered_from: 1_700_000_000_000,
              covered_to: 1_700_360_000_000,
              missing_bars: 0,
              earliest_known_epoch: null,
              window_depth: null,
            },
          ],
        },
      ]);
      vi.mocked(marketDataClient.startMarketDataDownload).mockResolvedValue({
        job_id: "dl_resilient",
        status: "running",
        entries: [],
        created_at: "2026-08-01T00:00:00Z",
        updated_at: "2026-08-01T00:00:00Z",
      });
      vi.mocked(marketDataClient.loadMarketDataDownload)
        .mockRejectedValueOnce(new Error("transient network glitch"))
        .mockResolvedValueOnce({
          job_id: "dl_resilient",
          status: "done",
          entries: [],
          created_at: "2026-08-01T00:00:00Z",
          updated_at: "2026-08-01T00:00:04Z",
        });

      const { result } = renderHook(() => useMarketDataRuntime({ enabled: true }));
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      await act(async () => {
        await result.current.startDownload({
          symbols: ["BTCUSDT"],
          timeframes: ["1h"],
          depth: { preset: "1y" },
        });
      });
      expect(result.current.activeJob?.status).toBe("running");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(2_000);
      });
      expect(result.current.syncError).not.toBeNull();
      expect(result.current.activeJob?.status).toBe("running");

      await act(async () => {
        await vi.advanceTimersByTimeAsync(3_000);
      });
      expect(result.current.syncError).toBeNull();
      expect(result.current.activeJob?.status).toBe("done");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("SettingsPage · 诊断", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
  });

  it("shows the data architecture and last migration inline instead of a migrations dialog", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "诊断" });
    await waitFor(() => expect(actions.loadMigrations).toHaveBeenCalled());

    expect(screen.getByText("数据架构与迁移")).toBeTruthy();
    expect(screen.getByText("v1")).toBeTruthy();
    expect(screen.getByText("最近迁移")).toBeTruthy();
    expect(screen.queryByText("本地数据迁移")).toBeNull();
    expect(screen.queryByRole("button", { name: "查看状态" })).toBeNull();
  });

  it("opens the licence and third-party inspector from the diagnostics page", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    const licenseRow = screen.getByText("许可与第三方声明").closest(".settings-action-row");
    fireEvent.click(within(licenseRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(await screen.findByRole("dialog", { name: "许可与第三方声明" })).not.toBeNull();
    expect(screen.getByText("Python 运行时")).toBeTruthy();
    expect(screen.getByText("许可全文（项目 Apache-2.0 + 例外）")).toBeTruthy();
    expect(screen.getAllByText(/KLineCharts/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/FastAPI/).length).toBeGreaterThan(0);
  });

  it("opens the disclaimer inspector from the diagnostics page", async () => {
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    const disclaimerRow = screen.getByText("免责声明").closest(".settings-action-row");
    fireEvent.click(within(disclaimerRow as HTMLElement).getByRole("button", { name: "查看说明" }));
    expect(await screen.findByRole("dialog", { name: "免责声明说明" })).not.toBeNull();
  });
});

describe("SettingsPage · 草稿诚实性与在途守卫", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
  });

  it("reflects candidate probe status on the model pill and clears dirty state when edits revert", async () => {
    const saved = makeSettings({
      model: { runtime_status: "connected", api_key_present: true, last_checked_at: "2026-07-01T00:00:00Z" },
    });
    stubCoreActions(saved);
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "ok",
      updated_at: "2026-07-17T00:00:00Z",
      checks: [{ check_id: "deepseek_model", status: "ok", detail: "ok", checked_at: "2026-07-17T00:00:00Z" }],
    });
    const unsavedChanges: boolean[] = [];

    render(
      <SettingsPage
        activeSection="models"
        onRuntimeSync={vi.fn()}
        onUnsavedChange={(dirty) => unsavedChanges.push(dirty)}
      />,
    );
    await screen.findByRole("heading", { name: "DeepSeek" });
    expect(await screen.findByText("已连接")).toBeTruthy();

    const keyInput = screen.getByLabelText("DeepSeek API 密钥");
    fireEvent.change(keyInput, { target: { value: "sk-bad-candidate" } });
    expect(screen.queryByText("已连接")).toBeNull();
    expect(screen.getByText("模型检测中")).toBeTruthy();

    actions.testModel.mockResolvedValueOnce({
      ok: false,
      message: "DeepSeek 连接测试失败",
      section_id: "models",
      runtime: {
        ...saved.model,
        runtime_status: "failed",
        error_message: "http_401",
        available_models: ["deepseek-flash"],
        last_checked_at: "2026-07-18T00:00:00Z",
      },
      available_models: ["deepseek-flash"],
    });
    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));
    expect(await screen.findByText("连接失败")).toBeTruthy();

    fireEvent.change(keyInput, { target: { value: "" } });
    await waitFor(() => expect(unsavedChanges.at(-1)).toBe(false));
    expect(screen.getByRole("button", { name: "保存设置" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "放弃更改" })).toBeNull();
    expect(screen.getByText("已连接")).toBeTruthy();
  });

  it("disables clear-key when no saved or draft key exists and enables discard on dirty editable tabs", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    const clearButton = screen.getByRole("button", { name: "清除密钥" });
    expect(clearButton.hasAttribute("disabled")).toBe(true);
    expect(screen.queryByRole("button", { name: "放弃更改" })).toBeNull();

    const keyInput = screen.getByLabelText("DeepSeek API 密钥") as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: "sk-temp-draft" } });
    expect(clearButton.hasAttribute("disabled")).toBe(false);

    const discardButton = screen.getByRole("button", { name: "放弃更改" });
    fireEvent.click(discardButton);
    expect(keyInput.value).toBe("");
    expect(clearButton.hasAttribute("disabled")).toBe(true);
    expect(screen.queryByRole("button", { name: "放弃更改" })).toBeNull();
  });

  it("reports in-flight mutation state during save and ignores aborted diagnostics on tab switch", async () => {
    let resolveSave!: (value: ReturnType<typeof makeSettings>) => void;
    actions.saveSettings.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSave = resolve;
        }),
    );
    actions.loadDiagnosticsSummary.mockImplementation(
      (_refresh?: boolean, options?: { signal?: AbortSignal }) =>
        new Promise<DiagnosticsSummaryResponse>((_resolve, reject) => {
          options?.signal?.addEventListener(
            "abort",
            () => reject(new DOMException("The operation was aborted.", "AbortError")),
            { once: true },
          );
        }),
    );

    const mutatingLog: boolean[] = [];
    const { rerender } = render(
      <SettingsPage
        activeSection="diagnostics"
        onMutatingChange={(mutating) => mutatingLog.push(mutating)}
        onRuntimeSync={vi.fn()}
      />,
    );
    await screen.findByRole("heading", { name: "诊断" });

    rerender(
      <SettingsPage
        activeSection="about"
        onMutatingChange={(mutating) => mutatingLog.push(mutating)}
        onRuntimeSync={vi.fn()}
      />,
    );
    rerender(
      <SettingsPage
        activeSection="models"
        onMutatingChange={(mutating) => mutatingLog.push(mutating)}
        onRuntimeSync={vi.fn()}
      />,
    );
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
    await waitFor(() => expect(mutatingLog.at(-1)).toBe(true));

    await act(async () => {
      resolveSave(makeSettings());
    });
    await waitFor(() => expect(mutatingLog.at(-1)).toBe(false));
  });
});

describe("SettingsPage · 使用说明", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings({ model: { api_key_present: false } });
    stubCoreActions(settings);
    stubModelActions(settings);
    stubDiagnosticsActions();
  });

  it("renders the read-only two-rail topology blueprint without save or reset buttons", async () => {
    render(<SettingsPage activeSection="guide" onRuntimeSync={vi.fn()} />);

    await screen.findByRole("heading", { name: "使用说明" });
    expect(screen.getByTestId("guide-topology")).toBeTruthy();
    expect(screen.getByTestId("guide-node-cockpit")).toBeTruthy();
    expect(screen.getByTestId("guide-node-strategic_anchor")).toBeTruthy();
    expect(screen.getByTestId("guide-node-canvas_recognition")).toBeTruthy();
    expect(screen.getByTestId("guide-node-chat_alerts")).toBeTruthy();
    expect(screen.getByText("为什么行情或期权提示地区受限（HTTP 451）或限流？")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "职责边界" })).toBeNull();

    expect(screen.queryByRole("button", { name: "保存设置" })).toBeNull();
    expect(screen.queryByRole("button", { name: "保存更改" })).toBeNull();
    expect(screen.queryByRole("button", { name: "恢复默认" })).toBeNull();
  });

  it("switches scenario highlights, node details, and real navigation actions", async () => {
    actions.loadDiagnosticsSummary.mockResolvedValue({
      overall_status: "attention",
      updated_at: "2026-12-11T10:00:00Z",
      checks: [
        { check_id: "deepseek_model", status: "fail", detail: "missing key", checked_at: "2026-12-11T10:00:00Z" },
        { check_id: "market_live", status: "ok", detail: "ok", checked_at: "2026-12-11T10:00:00Z" },
      ],
    });
    const onNavigateMode = vi.fn();
    const onSelectSection = vi.fn();

    render(
      <SettingsPage
        activeSection="guide"
        onRuntimeSync={vi.fn()}
        onNavigateMode={onNavigateMode}
        onSelectSection={onSelectSection}
      />,
    );

    await screen.findByRole("heading", { name: "使用说明" });
    await waitFor(() => expect(screen.getByText("模型未就绪")).toBeTruthy());
    expect(screen.getByText("行情已连通")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "单标的分析" }));
    expect(screen.getByTestId("guide-node-cockpit").className).toContain("is-dimmed");
    expect(screen.getByTestId("guide-node-canvas_recognition").getAttribute("aria-pressed")).toBe("true");
    const detailCard = screen.getByTestId("guide-node-detail");
    expect(within(detailCard).getByRole("heading", { name: "画布与识别" })).toBeTruthy();

    fireEvent.click(within(detailCard).getByRole("button", { name: "前往工作台" }));
    expect(onNavigateMode).toHaveBeenCalledWith("workspace");

    fireEvent.click(screen.getByRole("button", { name: "配置模型" }));
    expect(onSelectSection).toHaveBeenCalledWith("models");

    fireEvent.click(within(detailCard).getByRole("button", { name: "下一环节" }));
    expect(within(detailCard).getByRole("heading", { name: "多角色分析" })).toBeTruthy();
  });
});

describe("SettingsPage · 动作通知与恢复默认", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const settings = makeSettings();
    stubCoreActions(settings);
    stubModelActions(settings);
  });

  it("sends an explicit save result to the global notification", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
    await waitFor(() => expect(actions.saveSettings).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(notificationText()).toContain("设置已保存。"));
  });

  it("reports a save failure as a persistent notification instead of the old page footer", async () => {
    actions.saveSettings.mockRejectedValueOnce(new Error("offline"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
    await waitFor(() => expect(notificationText()).toContain("设置当前不可用"));
    expect(screen.queryByRole("status")?.textContent ?? "").not.toContain("设置当前不可用");
  });

  it("keeps the clear-key dialog open on failure and puts the reason in the notification", async () => {
    stubCoreActions(makeSettings({ model: { api_key_present: true } }));
    actions.clearModelKey.mockRejectedValueOnce(new Error("key store offline"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "清除密钥" }));
    fireEvent.click(await screen.findByRole("button", { name: "确认继续" }));

    expect(await screen.findByRole("dialog", { name: "清除 DeepSeek API 密钥" })).toBeTruthy();
    await waitFor(() => expect(notificationText()).toContain("DeepSeek 当前不可用"));
    expect(screen.getByRole("button", { name: "确认继续" })).toBeTruthy();
  });

  it("reports model test failure as a notification", async () => {
    actions.testModel.mockRejectedValueOnce(new Error("probe down"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.change(screen.getByLabelText("DeepSeek API 密钥"), {
      target: { value: "sk-test-key" },
    });
    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));
    await waitFor(() => expect(notificationText()).toContain("DeepSeek 当前不可用"));
  });

  it("reports an unsuccessful model probe response as an error notification instead of success", async () => {
    const settings = makeSettings({ model: { api_key_present: true } });
    stubCoreActions(settings);
    actions.testModel.mockResolvedValueOnce({
      ok: false,
      message: "DeepSeek 连接测试失败，请检查密钥与地址。",
      section_id: "models",
      runtime: { ...settings.model, runtime_status: "failed", error_message: "auth_failed" },
      available_models: settings.model.available_models,
    });
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "测试连接" }));
    await waitFor(() => expect(screen.getByLabelText("错误通知").textContent).toContain("DeepSeek 连接测试失败"));
  });

  it("reports diagnostics export success with the path", async () => {
    stubDiagnosticsActions();
    render(<SettingsPage activeSection="diagnostics" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "诊断" });

    fireEvent.click(screen.getByRole("button", { name: "导出" }));
    await waitFor(() => expect(actions.exportDiagnosticsBundle).toHaveBeenCalledWith());
    await waitFor(() => expect(notificationText()).toContain("诊断摘要已导出"));
    expect(notificationText()).toContain("/tmp/diag.zip");
  });

  it("confirms a reset before discarding all settings", async () => {
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    expect(actions.resetSettings).not.toHaveBeenCalled();
    expect(await screen.findByRole("dialog", { name: "恢复默认设置" })).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "确认继续" }));
    await waitFor(() => expect(actions.resetSettings).toHaveBeenCalledWith());
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "恢复默认设置" })).toBeNull());
    await waitFor(() => expect(screen.getByTestId("notification-card").textContent).toContain("已恢复默认设置"));
  });

  it("keeps the confirm dialog open and reports the failure as a persistent toast", async () => {
    actions.resetSettings.mockRejectedValueOnce(new Error("网关断了"));
    render(<SettingsPage activeSection="models" onRuntimeSync={vi.fn()} />);
    await screen.findByRole("heading", { name: "DeepSeek" });

    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    fireEvent.click(await screen.findByRole("button", { name: "确认继续" }));

    const dialog = await screen.findByRole("dialog", { name: "恢复默认设置" });
    expect(screen.getByRole("button", { name: "确认继续" })).toBeTruthy();
    expect(within(dialog).queryByRole("alert")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("notification-card").textContent).toContain("网关断了"));
  });
});
