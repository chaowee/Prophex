/**
 * 运行时配置：网关托管 index.html 时注入，源码 dev 时回退到 Vite 环境变量。
 *
 * token、origin、日志级别**不能在构建期决定**：同一个 dist 要服务任意安装、任意本地 token，
 * 否则每次 token 轮换或换一台机器都要重新构建。所有读取都发生在调用时，模块加载时缓存会
 * 让测试里后设的配置失效，也会让注入脚本与 bundle 的执行顺序变成隐式前提。
 */

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";

export type RuntimeLogLevel = "debug" | "info" | "warn" | "error";

interface ProphexRuntimeConfig {
  localToken?: string;
  gatewayOrigin?: string;
  logLevel?: string;
  /** 网关托管 index.html 时注入的当前 `system.language`；首帧语言据此确定。 */
  language?: string;
  /** 由 Tauri 桌面宿主启动网关时置真。 */
  desktopHost?: boolean;
}

declare global {
  interface Window {
    __PROPHEX_CONFIG__?: ProphexRuntimeConfig;
  }
}

function readRuntimeConfig(): ProphexRuntimeConfig | undefined {
  if (typeof window === "undefined") {
    return undefined;
  }
  return window.__PROPHEX_CONFIG__;
}

function normalizeOrigin(origin: string): string {
  return origin.replace(/\/+$/, "");
}

/** 首帧界面语言：托管模式读注入值，dev/缺失时回 zh-CN。 */
export function getInitialUiLanguage(): OutputLanguage {
  return normalizeOutputLanguage(readRuntimeConfig()?.language);
}

/**
 * 网关来源。运行时配置优先；`pnpm dev` 回退到 Vite 环境变量或同源代理；
 * 托管模式下回退到 `window.location.origin`，因此 `localhost` 与 `127.0.0.1` 都能用。
 */
export function getGatewayOrigin(): string {
  const runtimeOrigin = readRuntimeConfig()?.gatewayOrigin?.trim();
  if (runtimeOrigin) {
    return normalizeOrigin(runtimeOrigin);
  }
  if (import.meta.env.DEV) {
    const envOrigin = import.meta.env.VITE_PROPHEX_GATEWAY_ORIGIN?.trim();
    if (envOrigin) {
      return normalizeOrigin(envOrigin);
    }
  }
  if (typeof window === "undefined") {
    return "";
  }
  return normalizeOrigin(window.location.origin);
}

/** 本地 token。没有就是没有；调用方据此决定是不建连还是不带鉴权头。 */
export function getLocalToken(): string | undefined {
  const runtimeToken = readRuntimeConfig()?.localToken?.trim();
  if (runtimeToken) {
    return runtimeToken;
  }
  if (import.meta.env.DEV) {
    return import.meta.env.VITE_PROPHEX_LOCAL_TOKEN?.trim() || undefined;
  }
  return undefined;
}

/** 浏览器日志级别。无法识别的值按 info，不让一个拼错的配置把日志整体关掉。 */
export function getLogLevel(): RuntimeLogLevel {
  const runtimeLevel = readRuntimeConfig()?.logLevel?.trim().toLowerCase();
  const envLevel = import.meta.env.DEV ? import.meta.env.VITE_PROPHEX_LOG_LEVEL?.trim().toLowerCase() : undefined;
  const level = runtimeLevel || envLevel;
  if (level === "debug" || level === "warn" || level === "error") {
    return level;
  }
  return "info";
}
