import { afterEach, describe, expect, it, vi } from "vitest";

import { getGatewayOrigin, getLocalToken, getLogLevel } from "./runtime-config";

afterEach(() => {
  delete window.__PROPHEX_CONFIG__;
  vi.unstubAllEnvs();
});

describe("runtime config", () => {
  it("prefers the injected origin, then the dev env, then the page origin", () => {
    vi.stubEnv("VITE_PROPHEX_GATEWAY_ORIGIN", "http://env.test/");
    expect(getGatewayOrigin()).toBe("http://env.test");

    window.__PROPHEX_CONFIG__ = { gatewayOrigin: "http://runtime.test/" };
    expect(getGatewayOrigin()).toBe("http://runtime.test");

    window.__PROPHEX_CONFIG__ = { gatewayOrigin: "" };
    vi.unstubAllEnvs();
    expect(getGatewayOrigin()).toBe(window.location.origin);
  });

  it("prefers the injected token and keeps the dev env as a fallback", () => {
    vi.stubEnv("VITE_PROPHEX_LOCAL_TOKEN", "env-token");
    expect(getLocalToken()).toBe("env-token");

    window.__PROPHEX_CONFIG__ = { localToken: "runtime-token" };
    expect(getLocalToken()).toBe("runtime-token");

    window.__PROPHEX_CONFIG__ = { localToken: "" };
    vi.unstubAllEnvs();
    expect(getLocalToken()).toBeUndefined();
  });

  it("recognizes known log levels and falls back to info for unknown values", () => {
    window.__PROPHEX_CONFIG__ = { logLevel: "debug" };
    expect(getLogLevel()).toBe("debug");

    window.__PROPHEX_CONFIG__ = { logLevel: "verbose" };
    expect(getLogLevel()).toBe("info");
  });
});
