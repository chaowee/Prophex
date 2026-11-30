import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderWithUiLanguage } from "@/ui/testing/i18n-test-helper";

import { defineZhLabels, joinList, listSeparator, translate, useT, useUiLanguage } from "./ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

function LanguageProbe() {
  const t = useT();
  const language = useUiLanguage();
  return (
    <div>
      <span data-testid="language">{language}</span>
      <span data-testid="diagnostic">{t("诊断：{cause}", { cause: "timeout" })}</span>
      <span data-testid="hint">{t("网络或代理（VPN/CLASH）不通时常见")}</span>
      <span data-testid="modal-close">{t("关闭")}</span>
    </div>
  );
}

describe("ui language", () => {
  it("normalizes language values like the gateway", () => {
    expect(normalizeOutputLanguage("en")).toBe("en-US");
    expect(normalizeOutputLanguage("EN-us")).toBe("en-US");
    expect(normalizeOutputLanguage("zh")).toBe("zh-CN");
    expect(normalizeOutputLanguage(null)).toBe("zh-CN");
  });

  it("translates dictionary templates and interpolates params", () => {
    expect(translate("诊断：{cause}", "en-US", { cause: "timeout" })).toBe("Diagnostics: timeout");
    expect(translate("诊断：{cause}", "zh-CN", { cause: "timeout" })).toBe("诊断：timeout");
    expect(translate("网络或代理（VPN/CLASH）不通时常见", "en-US")).toBe("often a network or proxy (VPN/CLASH) issue");
  });

  it("joins lists with the language's punctuation", () => {
    expect(listSeparator("zh-CN")).toBe("、");
    expect(listSeparator("en-US")).toBe(", ");
    expect(joinList("zh-CN", ["A", "B"])).toBe("A、B");
    expect(joinList("en-US", ["A", "B"])).toBe("A, B");
    expect(joinList("en-US", ["A", "B"], "semicolon")).toBe("A; B");
  });

  it("keeps zh label tables as keys without changing them", () => {
    const table = defineZhLabels({ long: "做多", short: "做空" });
    expect(table).toEqual({ long: "做多", short: "做空" });
  });

  it("renders the initial language synchronously and updates document lang", async () => {
    renderWithUiLanguage(<LanguageProbe />, { language: "en-US" });

    expect(screen.getByTestId("language").textContent).toBe("en-US");
    expect(screen.getByTestId("diagnostic").textContent).toBe("Diagnostics: timeout");
    expect(screen.getByTestId("hint").textContent).toBe("often a network or proxy (VPN/CLASH) issue");
    expect(screen.getByTestId("modal-close").textContent).toBe("Close");
    await waitFor(() => expect(document.documentElement.lang).toBe("en-US"));
  });

  it("follows settings-updated events and normalizes the value", async () => {
    renderWithUiLanguage(<LanguageProbe />, { language: "zh-CN" });

    fireEvent(window, new CustomEvent("prophex:settings-updated", { detail: { system: { language: "en" } } }));

    await waitFor(() => expect(screen.getByTestId("language").textContent).toBe("en-US"));
    expect(screen.getByTestId("diagnostic").textContent).toBe("Diagnostics: timeout");
  });
});
