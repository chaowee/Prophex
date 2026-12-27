import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AnalysisOfflineCard } from "@/ui/domains/analysis/analysis-offline-card";
import { ChatSessionLibrary } from "@/ui/pages/workspace/chat/ChatSessionLibrary";
import { ReportDeleteDialog } from "@/ui/pages/workspace/report-delete-dialog";
import { makeDeleteReport } from "@/ui/pages/workspace/rail-content-test-helper";

import { expectNoCjk, renderWithUiLanguage } from "./i18n-test-helper";

describe("English UI surfaces", () => {
  it("translates the market diagnostic cause and hint instead of interpolating Chinese params", () => {
    const { container } = renderWithUiLanguage(
      <AnalysisOfflineCard
        cause="Binance live probe request_timeout"
        causeHint="网络或系统代理不通时常见"
        detail="实时行情暂不可用。请检查网关与 Binance 连接后重试。"
        onRetry={vi.fn()}
        title="实时行情暂不可用"
      />,
    );

    expect(screen.getByTestId("market-unavailable-cause").textContent).toBe(
      "Diagnostics: Market probe request timeout, often a network or system proxy issue",
    );
    expectNoCjk(container);
  });

  it("renders the session library and its inline delete confirmation in English", () => {
    const { container } = renderWithUiLanguage(
      <ChatSessionLibrary
        activeSessionId="chat_a"
        hasMoreSessions={false}
        isLoadingMoreSessions={false}
        isLoadingSessions={false}
        onLoadMore={vi.fn(async () => undefined)}
        onOpen={vi.fn()}
        onRemove={vi.fn(async () => undefined)}
        onRename={vi.fn(async () => undefined)}
        openSessionIds={["chat_a"]}
        sessions={[
          {
            session_id: "chat_a",
            title: "First session",
            model: "deepseek-flash",
            web_enabled: false,
            created_at: "2026-11-07T00:00:00+00:00",
            updated_at: "2026-11-07T00:00:00+00:00",
            has_active_turn: false,
          },
        ]}
        sessionsLoaded
        sessionsTotal={1}
      />,
    );

    const row = screen.getByRole("button", { name: "First session" }).closest("li");
    if (row === null) throw new Error("row missing");
    fireEvent.click(within(row).getByRole("button", { name: "Delete" }));

    expect(within(row).getByText("Delete this session and all of its records? This cannot be undone.")).toBeTruthy();
    expectNoCjk(container);
  });

  it("renders the report delete dialog and its subject details in English", () => {
    const { baseElement } = renderWithUiLanguage(
      <ReportDeleteDialog
        onClose={vi.fn()}
        onDelete={vi.fn(async () => null)}
        report={makeDeleteReport("rpt_i18n", { status: "completed" })}
      />,
    );

    const dialog = screen.getByRole("dialog", { name: "Delete report" });
    expect(within(dialog).getByText("BTCUSDT")).toBeTruthy();
    expect(within(dialog).getByText("Completed")).toBeTruthy();
    expectNoCjk(baseElement);
  });
});
