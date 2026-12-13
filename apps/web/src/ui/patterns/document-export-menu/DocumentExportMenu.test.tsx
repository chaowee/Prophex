import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NotificationProvider } from "@/ui/notifications/notification-context";
import { NotificationViewport } from "@/ui/notifications/NotificationViewport";
import { expectNoCjk, renderWithUiLanguage } from "@/ui/testing/i18n-test-helper";

import { DocumentExportMenu } from "./DocumentExportMenu";

describe("DocumentExportMenu", () => {
  it("opens the three-item menu, runs each export action, and closes on Escape or outside click", () => {
    const onExportHtml = vi.fn();
    const onExportMarkdown = vi.fn();
    const onPrint = vi.fn();

    render(
      <div>
        <button type="button">外部区域</button>
        <DocumentExportMenu
          menuLabel="导出报告"
          onExportHtml={onExportHtml}
          onExportMarkdown={onExportMarkdown}
          onPrint={onPrint}
        />
      </div>,
    );

    const trigger = screen.getByRole("button", { name: "导出" });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(trigger.getAttribute("aria-haspopup")).toBe("menu");
    expect(screen.queryByRole("menu")).toBeNull();

    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(trigger.className).toContain("is-open");
    const menu = screen.getByRole("menu", { name: "导出报告" });
    expect(menu.closest("[data-overlay-presence]")?.getAttribute("data-state")).toBe("open");

    const items = screen.getAllByRole("menuitem");
    expect(items).toHaveLength(3);

    fireEvent.click(items[0]!);
    expect(onExportHtml).toHaveBeenCalledTimes(1);
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(trigger);
    expect(menu.closest("[data-overlay-presence]")?.getAttribute("data-state")).toBe("closed");

    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /Markdown 文档/ }));
    expect(onExportMarkdown).toHaveBeenCalledTimes(1);

    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /打印 \/ 存为 PDF/ }));
    expect(onPrint).toHaveBeenCalledTimes(1);

    fireEvent.click(trigger);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(trigger);

    fireEvent.click(trigger);
    fireEvent.pointerDown(screen.getByRole("button", { name: "外部区域" }));
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("supports WAI-ARIA keyboard navigation, left-edge alignment flip, and async busy lock", async () => {
    let resolveHtml!: (ok: boolean) => void;
    const onExportHtml = vi.fn(
      () =>
        new Promise<boolean>((resolve) => {
          resolveHtml = resolve;
        }),
    );

    render(<DocumentExportMenu onExportHtml={onExportHtml} onExportMarkdown={vi.fn()} onPrint={vi.fn()} />);

    const trigger = screen.getByRole("button", { name: "导出" }) as HTMLButtonElement;
    vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue({
      left: 10,
      right: 120,
      top: 0,
      bottom: 30,
      width: 110,
      height: 30,
      x: 10,
      y: 0,
      toJSON: () => ({}),
    });

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const menu = screen.getByRole("menu");
    expect(menu.className).toContain("document-export-menu__panel--align-left");
    const items = screen.getAllByRole("menuitem");
    expect(document.activeElement).toBe(items[0]);

    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(items[1]);
    fireEvent.keyDown(menu, { key: "End" });
    expect(document.activeElement).toBe(items[2]);
    fireEvent.keyDown(menu, { key: "Home" });
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    expect(document.activeElement).toBe(items[2]);

    fireEvent.keyDown(menu, { key: "Tab" });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");

    fireEvent.keyDown(trigger, { key: "ArrowUp" });
    expect(document.activeElement).toBe(screen.getAllByRole("menuitem")[2]);

    fireEvent.click(screen.getAllByRole("menuitem")[0]!);
    expect(onExportHtml).toHaveBeenCalledTimes(1);
    expect(trigger.disabled).toBe(true);
    expect(trigger.getAttribute("aria-busy")).toBe("true");
    expect(trigger.textContent).toContain("导出中…");

    await act(async () => {
      resolveHtml(true);
    });
    expect(trigger.disabled).toBe(false);
    expect(trigger.textContent).toContain("导出");
  });

  it("renders clean English labels with zero CJK leakage", () => {
    const { container } = renderWithUiLanguage(
      <DocumentExportMenu onExportHtml={vi.fn()} onExportMarkdown={vi.fn()} onPrint={vi.fn()} />,
      { language: "en-US" },
    );
    fireEvent.click(screen.getByRole("button", { name: "Export" }));
    expect(screen.getByRole("menuitem", { name: /Standalone HTML/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /Markdown/ })).toBeTruthy();
    expect(screen.getByRole("menuitem", { name: /Print \/ Save as PDF/ })).toBeTruthy();
    expectNoCjk(container);
  });

  it("shows desktop saved path, stays silent on cancel, and reports write failure honestly", async () => {
    const onExportHtml = vi
      .fn()
      .mockResolvedValueOnce({ saved: false, cancelled: true, path: null, via: "desktop" })
      .mockResolvedValueOnce({ saved: true, path: "E:\\Prophex\\data\\exports\\doc.html", via: "desktop" });
    const onExportMarkdown = vi
      .fn()
      .mockResolvedValueOnce({ saved: false, path: null, via: "desktop", errorKind: "write_failed" });

    render(
      <NotificationProvider>
        <DocumentExportMenu onExportHtml={onExportHtml} onExportMarkdown={onExportMarkdown} onPrint={vi.fn()} />
        <NotificationViewport />
      </NotificationProvider>,
    );

    const trigger = screen.getByRole("button", { name: "导出" });
    // 1) 取消保存必须静默：不弹成功也不弹错误通知
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /HTML 独立文档/ }));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.queryByTestId("notification-card")).toBeNull();

    // 2) 保存成功展示落盘路径与完整路径 tooltip
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /HTML 独立文档/ }));
    await waitFor(() => {
      const card = screen.getByTestId("notification-card");
      const msg = card.querySelector(".notification-card__message");
      expect(msg?.textContent).toBe("已导出到 E:\\Prophex\\data\\exports\\doc.html");
      expect(msg?.getAttribute("title")).toBe("E:\\Prophex\\data\\exports\\doc.html");
    });

    // 3) 写入失败明确提示无法写入所选位置
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /Markdown 文档/ }));
    await waitFor(() => {
      const messages = Array.from(document.querySelectorAll(".notification-card__message")).map((el) => el.textContent);
      expect(messages).toContain("导出失败：无法写入所选位置");
    });
  });
});
