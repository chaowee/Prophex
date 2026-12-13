import { render, type RenderOptions, type RenderResult } from "@testing-library/react";
import { afterEach, expect } from "vitest";
import type { ReactElement, ReactNode } from "react";

import "@/ui/testing/preload-en-copy";
import { setCurrentUiLanguage, UiLanguageProvider } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";

const CJK = /[\u3400-\u9fff（），。；：！？、「」『』【】《》]/;
const CJK_ATTRIBUTES = ["title", "aria-label", "aria-description", "placeholder", "alt"] as const;

type UiLanguageRenderOptions = Omit<RenderOptions, "wrapper"> & {
  language?: OutputLanguage;
};

/** 以指定界面语言渲染；测试进程里词典已经注册，Provider 同步给出首帧语言。 */
export function renderWithUiLanguage(
  ui: ReactElement,
  { language = "en-US", ...options }: UiLanguageRenderOptions = {},
): RenderResult {
  return render(ui, {
    ...options,
    wrapper: ({ children }: { children: ReactNode }) => (
      <UiLanguageProvider initialLanguage={language}>{children}</UiLanguageProvider>
    ),
  });
}

type CjkLeakOptions = {
  /** 内容语言明确不是 UI 语言的子树：模型正文/旧报告内容。 */
  ignoreSelectors?: readonly string[];
};

function isIgnored(element: Element, selectors: readonly string[]): boolean {
  return selectors.some((selector) => element.closest(selector) !== null);
}

/**
 * 收集 en-US 界面里仍露出的 CJK。扫 textContent 覆盖不到的属性名（title/aria-label 等）；
 * 模型正文等“内容不是 UI chrome”的子树用 `ignoreSelectors` 排除，不在测试里假装它是漏翻。
 */
export function findCjkLeaks(root: ParentNode, options: CjkLeakOptions = {}): string[] {
  const ignoreSelectors = options.ignoreSelectors ?? [];
  const leaks: string[] = [];
  const doc = root instanceof Document ? root : root.ownerDocument;
  if (doc === null) return leaks;

  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
    const text = node.nodeValue?.trim() ?? "";
    if (!text || !CJK.test(text)) continue;
    const parent = node.parentElement;
    if (parent === null) continue;
    if (parent.closest("script,style") !== null) continue;
    if (isIgnored(parent, ignoreSelectors)) continue;
    leaks.push(`text: ${text.slice(0, 120)}`);
  }

  const elements = root instanceof Element ? [root, ...root.querySelectorAll("*")] : [...root.querySelectorAll("*")];
  for (const element of elements) {
    if (element.closest("script,style") !== null) continue;
    if (isIgnored(element, ignoreSelectors)) continue;
    for (const attribute of CJK_ATTRIBUTES) {
      const value = element.getAttribute(attribute)?.trim();
      if (value && CJK.test(value)) leaks.push(`${attribute}: ${value.slice(0, 120)}`);
    }
  }
  return leaks;
}

/** 断言当前渲染树没有 CJK；失败时列出命中的文本/属性，便于定位。 */
export function expectNoCjk(root: ParentNode, options?: CjkLeakOptions): void {
  expect(findCjkLeaks(root, options)).toEqual([]);
}

afterEach(() => {
  setCurrentUiLanguage("zh-CN");
  document.documentElement.lang = "zh-CN";
});
