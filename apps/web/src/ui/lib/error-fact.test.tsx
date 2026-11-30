/**
 * 错误事实的语言契约：持久错误面存事实、渲染时组装，语言切换后横幅跟着换面。
 *
 * 钉的是"错误文案不是捕获时的一次性句子"：同一个事实在两种界面语言下必须各出各的句子，
 * 嵌套参数（原因/字段名）也一起换面。
 */

import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MarketDataStorageSection } from "@/ui/pages/settings/MarketDataStorageSection";
import { logger } from "@/ui/lib/logger";
import { NotificationViewport } from "@/ui/notifications/NotificationViewport";
import { NotificationProvider } from "@/ui/notifications/notification-context";
import { useNotify } from "@/ui/notifications/notification-contract";
import { renderWithUiLanguage } from "@/ui/testing/i18n-test-helper";

import {
  formatErrorFact,
  gatewayErrorFact,
  GatewayRequestError,
  KeyedError,
  messageFactId,
  type ErrorFact,
} from "./gateway-client";
import { setCurrentUiLanguage, useT } from "./i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";

const NOTICE: ErrorFact = {
  kind: "key",
  zh: "{field}已修正到 {value}",
  // 参数里的中文标签也是键：纯字符串会被原样插入，那就把"翻译时机"留给了捕获方。
  params: { field: { kind: "key", zh: "网关状态同步间隔（秒）" }, value: 30 },
};

const GATEWAY_FAILURE = gatewayErrorFact(new Error("boom"), "会话");

function ErrorSurface() {
  // 渲染点必须订阅语言上下文（真实渲染点都调 useT）：语言切换时它们才会重渲染，
  // 事实在那次重渲染里按新语言组装。只存事实、不订阅的组件不会自动换面。
  useT();
  return (
    <div>
      <p data-testid="notice">{formatErrorFact(NOTICE)}</p>
      <p data-testid="gateway">{formatErrorFact(GATEWAY_FAILURE)}</p>
      <p data-testid="nested">
        {formatErrorFact({
          kind: "key",
          zh: "{reason}——任务已经建起来了，稍后会在任务列表里出现。",
          params: { reason: GATEWAY_FAILURE },
        })}
      </p>
    </div>
  );
}

function switchLanguage(language: OutputLanguage) {
  act(() => {
    window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: { language } } }));
  });
}

describe("error facts", () => {
  it("re-composes a stored fact in the current UI language", () => {
    renderWithUiLanguage(<ErrorSurface />, { language: "zh-CN" });

    expect(screen.getByTestId("notice").textContent).toBe("网关状态同步间隔（秒）已修正到 30");
    expect(screen.getByTestId("gateway").textContent).toBe("会话当前不可用。");
    expect(screen.getByTestId("nested").textContent).toBe(
      "会话当前不可用。——任务已经建起来了，稍后会在任务列表里出现。",
    );

    switchLanguage("en-US");

    expect(screen.getByTestId("notice").textContent).toBe("Gateway status sync interval (s) corrected to 30");
    expect(screen.getByTestId("gateway").textContent).toBe("Session is currently unavailable.");
    expect(screen.getByTestId("nested").textContent).toBe(
      "Session is currently unavailable. — the task has already been created; it will appear in the task list shortly.",
    );

    switchLanguage("zh-CN");

    expect(screen.getByTestId("notice").textContent).toBe("网关状态同步间隔（秒）已修正到 30");
  });

  it("re-translates a KeyedError instead of freezing the language it was thrown in", () => {
    // 抛出处只带词典键：捕获时是什么语言无关紧要，渲染时才定。
    expect(formatErrorFact(gatewayErrorFact(new KeyedError("发送失败"), "会话"))).toBe("发送失败");
  });

  it("keeps a toast in the current language when the UI switches under it", () => {
    function RaiseToast() {
      const notify = useNotify();
      return (
        <button type="button" onClick={() => notify.error({ kind: "key", zh: "设置已保存。" })}>
          raise
        </button>
      );
    }

    renderWithUiLanguage(
      <NotificationProvider>
        <NotificationViewport />
        <RaiseToast />
      </NotificationProvider>,
      { language: "zh-CN" },
    );

    /** 通知卡片上的正文（屏幕阅读器播报区也渲染同一句，断言只看卡片）。 */
    const cardText = () => document.querySelector(".notification-card__message")?.textContent ?? null;

    act(() => screen.getByRole("button", { name: "raise" }).click());
    expect(cardText()).toBe("设置已保存。");

    switchLanguage("en-US");

    // 常驻错误提示不因语言切换而消失，也不停在旧语言里。
    expect(cardText()).toBe("Settings saved.");
  });

  it("re-renders a real settings banner from its stored fact", () => {
    // 真实渲染面（设置页「存储」区）：槽位里存的是网关错误事实，不是句子。
    const { container } = renderWithUiLanguage(
      <MarketDataStorageSection
        confirmingSymbol={null}
        deleteError={null}
        deletingSymbol={null}
        error={gatewayErrorFact(new Error("boom"), "行情库")}
        loading={false}
        onAskDelete={() => undefined}
        onCancelDelete={() => undefined}
        onConfirmDelete={() => undefined}
        onReload={() => undefined}
        report={null}
      />,
      { language: "zh-CN" },
    );

    const banner = () => container.querySelector(".settings-inspector-empty[role='alert']")?.textContent ?? null;
    expect(banner()).toContain("行情库当前不可用。");

    switchLanguage("en-US");

    expect(banner()).toContain("Market data store is currently unavailable.");
    expect(banner()).toContain("Could not read storage");
  });

  it("serializes Error instances and circular details safely in messageFactId", () => {
    const errA = new GatewayRequestError("alpha", { status: 502, kind: "server" });
    const errB = new GatewayRequestError("beta", { status: 503, kind: "server" });
    expect(messageFactId(gatewayErrorFact(errA, "设置"))).not.toBe(messageFactId(gatewayErrorFact(errB, "设置")));
    expect(messageFactId(gatewayErrorFact(errA, "设置"))).toContain('"message":"alpha"');
    expect(messageFactId(gatewayErrorFact(errA, "设置"))).toContain('"status":502');

    const circular: Record<string, unknown> = { label: "loop" };
    circular.self = circular;
    expect(() => messageFactId(gatewayErrorFact(circular, "设置"))).not.toThrow();
    expect(messageFactId(gatewayErrorFact(circular, "设置"))).toContain("[Circular]");
  });

  it("does not emit missing-key warnings when formatting English gateway sentences in en-US", () => {
    const warnSpy = vi.spyOn(logger, "warn").mockImplementation(() => undefined);
    setCurrentUiLanguage("en-US");
    try {
      expect(formatErrorFact("DeepSeek connection test succeeded.")).toBe("DeepSeek connection test succeeded.");
      expect(warnSpy).not.toHaveBeenCalled();
    } finally {
      setCurrentUiLanguage("zh-CN");
      warnSpy.mockRestore();
    }
  });
});
