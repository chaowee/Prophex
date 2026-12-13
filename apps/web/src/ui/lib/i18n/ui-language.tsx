import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import { logger } from "@/ui/lib/logger";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

/**
 * 界面语言（与报告输出语言同一份值域）：设置里的 `system.language` 决定整个界面的文案面。
 *
 * 中文面是定稿基线：组件里的中文字面量就是 zh 文案，也是词典的键；
 * 英文面住在 `en-copy/` 词典里，仅在界面语言为 `en-US` 时按需加载，避免中文首屏同步解析整张英文词表。
 */
const UiLanguageContext = createContext<OutputLanguage>("zh-CN");

type EnCopy = Record<string, string>;

let enCopy: EnCopy = {};
let enCopyLoaded = false;
let enCopyPromise: Promise<void> | null = null;

/** 由词典索引在模块加载时注册（`en-copy/index.ts`），测试亦可整表替换。 */
export function registerEnCopy(table: EnCopy): void {
  enCopy = table;
  enCopyLoaded = true;
}

/** 按需加载英文词典分包；已注册时立即兑现，失败时释放缓存 promise 允许后续重试。 */
export function ensureEnCopyLoaded(): Promise<void> {
  if (enCopyLoaded) return Promise.resolve();
  enCopyPromise ??= import("./en-copy")
    .then((module) => {
      registerEnCopy(module.EN_COPY);
    })
    .catch((error: unknown) => {
      enCopyPromise = null;
      throw error;
    });
  return enCopyPromise;
}

let currentLanguage: OutputLanguage = "zh-CN";

/** Provider 渲染期同步；非 React 模块的 `tStatic` 读它。 */
export function setCurrentUiLanguage(value: OutputLanguage): void {
  currentLanguage = normalizeOutputLanguage(value);
}

/** 当前界面语言（非 React 上下文用；React 组件用 `useUiLanguage`）。 */
export function currentUiLanguage(): OutputLanguage {
  return currentLanguage;
}

/** 标记一张“值本身就是 zh 词典键”的静态表。 */
export function defineZhLabels<Table extends Record<string, string>>(table: Table): Table {
  return table;
}

/** 标记一个计算出来的 zh 词典键（用于 `t(zhKey("…"))` 或返回 key 的纯函数）。 */
export function zhKey(value: string): string {
  return value;
}

/** 列表分隔符：中文用顿号/分号，英文用逗号/分号加空格。 */
export function listSeparator(language: OutputLanguage, kind: "comma" | "semicolon" = "comma"): string {
  if (normalizeOutputLanguage(language) === "en-US") {
    return kind === "semicolon" ? "; " : ", ";
  }
  return kind === "semicolon" ? "；" : "、";
}

/** 按界面语言连接列表；调用点不再自己写 `join("、")`。 */
export function joinList(
  language: OutputLanguage,
  items: readonly string[],
  kind: "comma" | "semicolon" = "comma",
): string {
  return items.join(listSeparator(language, kind));
}

/** `t` 的非 React 版：给不能挂 hook 的模块（presentation、纯工具）用。 */
export function tStatic(zh: string, params?: Record<string, string | number>, key?: string): string {
  return translate(zh, currentLanguage, params, key);
}

function interpolate(template: string, params: Record<string, string | number> | undefined): string {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (whole, key: string) => (key in params ? String(params[key]) : whole));
}

export function translate(
  zh: string,
  language: OutputLanguage,
  params?: Record<string, string | number>,
  key?: string,
): string {
  if (normalizeOutputLanguage(language) !== "en-US") return interpolate(zh, params);
  const template = enCopy[key ?? zh] ?? zh;
  return interpolate(template, params);
}

const missingLogged = new Set<string>();

function warnMissingEnCopy(zh: string): void {
  if (missingLogged.has(zh)) return;
  missingLogged.add(zh);
  logger.warn("en copy missing; the Chinese text leaks into the English UI", { key: zh });
}

type UiLanguageLoader = (options: { signal: AbortSignal }) => Promise<{
  system: { language: string | null };
}>;

type UiLanguageProviderProps = {
  children: ReactNode;
  loadLanguage?: UiLanguageLoader;
  initialLanguage?: OutputLanguage;
};

export function UiLanguageProvider({ children, loadLanguage, initialLanguage = "zh-CN" }: UiLanguageProviderProps) {
  const [language, setLanguage] = useState<OutputLanguage>(() =>
    initialLanguage === "en-US" && !enCopyLoaded ? "zh-CN" : initialLanguage,
  );
  const requestRef = useRef<AbortController | null>(null);
  const langSwitchSeqRef = useRef(0);
  setCurrentUiLanguage(language);

  const applyLanguage = useCallback((value: string | null | undefined) => {
    const next = normalizeOutputLanguage(value);
    const seq = ++langSwitchSeqRef.current;
    if (next === "en-US" && !enCopyLoaded) {
      void ensureEnCopyLoaded()
        .then(() => {
          if (langSwitchSeqRef.current === seq) {
            setLanguage("en-US");
          }
        })
        .catch((error: unknown) => {
          logger.warn("load en-copy bundle failed; keeping current UI language", { error: String(error) });
        });
      return;
    }
    setLanguage(next);
  }, []);

  useEffect(() => {
    if (initialLanguage === "en-US" && !enCopyLoaded) {
      applyLanguage("en-US");
    }
  }, [applyLanguage, initialLanguage]);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  useEffect(() => {
    if (!loadLanguage) return;
    const controller = new AbortController();
    requestRef.current = controller;
    loadLanguage({ signal: controller.signal })
      .then((settings) => {
        if (controller.signal.aborted) return;
        applyLanguage(settings.system.language);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        logger.warn("loadSettings for UI language failed; keeping the current language", {
          error: String(error),
        });
      });
    return () => controller.abort();
  }, [applyLanguage, loadLanguage]);

  useEffect(() => {
    const onSettingsUpdated = (event: Event) => {
      const system = (event as CustomEvent<{ system?: { language?: string | null } }>).detail?.system;
      if (system) applyLanguage(system.language);
    };
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
  }, [applyLanguage]);

  return <UiLanguageContext.Provider value={language}>{children}</UiLanguageContext.Provider>;
}

export function useUiLanguage(): OutputLanguage {
  return useContext(UiLanguageContext);
}

export function useT() {
  const language = useUiLanguage();
  return useCallback(
    (zh: string, params?: Record<string, string | number>, key?: string): string => {
      const text = translate(zh, language, params, key);
      if (language === "en-US" && enCopyLoaded && enCopy[key ?? zh] === undefined) warnMissingEnCopy(key ?? zh);
      return text;
    },
    [language],
  );
}

export function tWarn(zh: string, params?: Record<string, string | number>, key?: string): string {
  const text = tStatic(zh, params, key);
  if (currentLanguage === "en-US" && enCopyLoaded && enCopy[key ?? zh] === undefined) warnMissingEnCopy(key ?? zh);
  return text;
}
