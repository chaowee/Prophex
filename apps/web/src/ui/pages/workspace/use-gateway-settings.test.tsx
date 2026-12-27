import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ loadSettings: vi.fn() }));

vi.mock("@/ui/domains/settings/settings-client", () => ({ loadSettings: mocks.loadSettings }));

import { useGatewaySettings } from "./use-gateway-settings";

function settingsResponse(
  overrides: {
    language?: string;
    availableModels?: string[];
    defaultModel?: string;
    visionModels?: string[];
  } = {},
) {
  return {
    // 这个 hook 只消费 `system.language` 与 model 相关的块；其余块在各自域的测试里。
    system: { language: overrides.language ?? "zh-CN" },
    model: { available_models: overrides.availableModels ?? [] },
    chat_model: { model: overrides.defaultModel ?? "" },
    capabilities: overrides.visionModels === undefined ? undefined : { chat_vision_models: overrides.visionModels },
  };
}

beforeEach(() => {
  mocks.loadSettings.mockReset();
});

describe("useGatewaySettings", () => {
  it("设置页保存之后立刻生效，不必刷新页面", async () => {
    // 这条通道是既有的（网关状态同步间隔一直在用）：把它接上，输出语言
    // 就不再"只在挂载时读一次"——同区块另一行是即时的，两行不该有两种生效时机。
    mocks.loadSettings
      .mockResolvedValueOnce(settingsResponse({ language: "zh-CN" }))
      .mockResolvedValueOnce(settingsResponse({ language: "en-US" }));
    const { result } = renderHook(() => useGatewaySettings({ gatewayFailure: null }));
    await waitFor(() => expect(result.current.outputLanguage).toBe("zh-CN"));

    act(() => {
      window.dispatchEvent(
        new CustomEvent("prophex:settings-updated", {
          detail: { system: { language: "en-US" } },
        }),
      );
    });

    expect(result.current.outputLanguage).toBe("en-US");

    // 事件处理器还会再读一次设置；在 act 内等它落地，避免更新发生在测试之外。
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("模型检查状态跃迁时重读一次设置", async () => {
    // 服务端节拍与前端心跳每轮真探测；跃迁事件说明清单的权威答案变了——
    // DeepSeek 侧上架/下架模型或密钥失效，抽屉清单不再停留在挂载那一刻。
    mocks.loadSettings
      .mockResolvedValueOnce(settingsResponse({ availableModels: ["deepseek-flash"] }))
      .mockResolvedValueOnce(settingsResponse({ availableModels: ["deepseek-flash", "deepseek-v4-pro"] }));
    const { result } = renderHook(() => useGatewaySettings({ gatewayFailure: null }));
    await waitFor(() => expect(result.current.availableModels).toEqual(["deepseek-flash"]));

    act(() => {
      window.dispatchEvent(new CustomEvent("prophex:model-status-updated"));
    });

    await waitFor(() => expect(result.current.availableModels).toEqual(["deepseek-flash", "deepseek-v4-pro"]));
  });

  it("网关由「够不着」变可达时重读一次", async () => {
    // 只在挂载时问一遍的话，一次转瞬即逝的失败会让语言永远停在上一次的值。
    mocks.loadSettings.mockRejectedValueOnce(new Error("gateway unreachable"));
    const { result, rerender } = renderHook(
      ({ gatewayFailure }: { gatewayFailure: "unreachable" | null }) => useGatewaySettings({ gatewayFailure }),
      { initialProps: { gatewayFailure: "unreachable" as "unreachable" | null } },
    );

    await waitFor(() => expect(mocks.loadSettings).toHaveBeenCalledTimes(1));
    expect(result.current.outputLanguage).toBe("zh-CN");

    mocks.loadSettings.mockResolvedValue(settingsResponse({ language: "en-US" }));
    rerender({ gatewayFailure: null });

    await waitFor(() => expect(result.current.outputLanguage).toBe("en-US"));
    expect(mocks.loadSettings).toHaveBeenCalledTimes(2);
  });

  it("一次读失败不会把已经读到的语言退回默认值", async () => {
    // 设置页刚保存的值随事件**立即**生效（它就是权威）；事件之后那次重读失败时，
    // 生效中的值原地保留——那不是"回到默认"，是"没改"。
    mocks.loadSettings.mockResolvedValueOnce(settingsResponse({ language: "en-US" }));
    const { result } = renderHook(() => useGatewaySettings({ gatewayFailure: null }));
    await waitFor(() => expect(result.current.outputLanguage).toBe("en-US"));

    mocks.loadSettings.mockRejectedValueOnce(new Error("boom"));
    act(() => {
      window.dispatchEvent(
        new CustomEvent("prophex:settings-updated", {
          detail: { system: { language: "en-US" } },
        }),
      );
    });

    await waitFor(() => expect(mocks.loadSettings).toHaveBeenCalledTimes(2));
    expect(result.current.outputLanguage).toBe("en-US");
  });

  it("同一次读取带出可用模型、默认会话模型与能读图的模型", async () => {
    mocks.loadSettings.mockResolvedValue(
      settingsResponse({
        availableModels: ["deepseek-v4-pro"],
        defaultModel: "deepseek-flash",
        visionModels: ["deepseek-flash"],
      }),
    );
    const { result } = renderHook(() => useGatewaySettings({ gatewayFailure: null }));

    await waitFor(() => expect(result.current.availableModels).toEqual(["deepseek-v4-pro"]));
    expect(result.current.defaultModel).toBe("deepseek-flash");
    expect(result.current.chatVisionModels).toEqual(["deepseek-flash"]);
    expect(result.current.settingsLoadFailed).toBe(false);
  });

  it("exposes settingsLoadFailed on initial failure and clears it via retryLoadSettings", async () => {
    mocks.loadSettings
      .mockRejectedValueOnce(new Error("settings offline"))
      .mockResolvedValueOnce(settingsResponse({ defaultModel: "deepseek-flash", availableModels: ["deepseek-flash"] }));
    const { result } = renderHook(() => useGatewaySettings({ gatewayFailure: null }));

    await waitFor(() => expect(result.current.settingsLoadFailed).toBe(true));
    expect(result.current.defaultModel).toBe("");

    await act(async () => {
      await result.current.retryLoadSettings();
    });
    expect(result.current.settingsLoadFailed).toBe(false);
    expect(result.current.defaultModel).toBe("deepseek-flash");
  });
});
