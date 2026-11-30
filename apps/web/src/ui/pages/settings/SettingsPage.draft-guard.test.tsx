import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithNotifications as render } from "@/ui/notifications/notification-test-helper";
import { SettingsPage } from "./SettingsPage";
import {
  clientActions as actions,
  stubCoreActions,
  stubDiagnosticsActions,
  stubModelActions,
} from "./settings-page-test-harness";
import { makeSettings } from "./settings-response-test-helper";
import type { DiagnosticsSummaryResponse } from "./settings-client";

vi.mock("./settings-client", async () => {
  const { clientActions } = await import("./settings-page-test-harness");
  return { ...clientActions };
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

    // 输入未测试的新候选密钥：胶囊不得继续冒充已保存密钥的「已连接」。
    const keyInput = screen.getByLabelText("DeepSeek API 密钥");
    fireEvent.change(keyInput, { target: { value: "sk-bad-candidate" } });
    expect(screen.queryByText("已连接")).toBeNull();
    expect(screen.getByText("模型检测中")).toBeTruthy();

    // 测试候选密钥失败，响应改写只读元数据（last_checked_at / error_message / available_models）。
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

    // 用户清空候选密钥撤回修改：只读探测元数据差异不得残留幽灵脏状态，胶囊恢复已保存的「已连接」。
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

    // 从诊断切到关于再切回模型：在途诊断请求被取消，不得留下伪造的「诊断失败」。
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
