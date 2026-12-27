import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchGatewayJson } = vi.hoisted(() => ({ fetchGatewayJson: vi.fn() }));

vi.mock("@/ui/lib/gateway-client", () => ({ fetchGatewayJson }));

import {
  DIAGNOSTICS_REFRESH_TIMEOUT_MS,
  MODEL_ACTION_TIMEOUT_MS,
  loadDiagnosticsSummary,
  loadSettings,
  refreshModelModels,
  testModel,
} from "./settings-client";

describe("model actions", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchGatewayJson.mockResolvedValue({ message: "ok", runtime: {} });
  });

  it("waits longer than the global budget: the gateway is still talking to the provider", async () => {
    // provider_request_timeout_seconds 默认 1800s，30s 会把一次正常的慢探测说成超时。
    await testModel();
    expect(fetchGatewayJson).toHaveBeenCalledWith("/api/v1/settings/model/test", {
      method: "POST",
      timeoutMs: MODEL_ACTION_TIMEOUT_MS,
    });

    await refreshModelModels();
    expect(fetchGatewayJson).toHaveBeenCalledWith("/api/v1/settings/model/models", {
      method: "POST",
      timeoutMs: MODEL_ACTION_TIMEOUT_MS,
    });

    await testModel({ base_url: "https://api.deepseek.com", api_key: "sk-candidate" });
    expect(fetchGatewayJson).toHaveBeenLastCalledWith("/api/v1/settings/model/test", {
      method: "POST",
      timeoutMs: MODEL_ACTION_TIMEOUT_MS,
      body: JSON.stringify({ base_url: "https://api.deepseek.com", api_key: "sk-candidate" }),
    });
  });

  it("gives an explicit diagnostics refresh its own budget, but not the heartbeat poll", async () => {
    await loadDiagnosticsSummary(true);
    expect(fetchGatewayJson).toHaveBeenLastCalledWith("/api/v1/diagnostics/summary?refresh=true", {
      timeoutMs: DIAGNOSTICS_REFRESH_TIMEOUT_MS,
    });

    await loadDiagnosticsSummary();
    expect(fetchGatewayJson).toHaveBeenLastCalledWith("/api/v1/diagnostics/summary", {});
  });

  it("coalesces concurrent startup loadSettings calls into one HTTP request", async () => {
    fetchGatewayJson.mockResolvedValue({ data: { system: { language: "zh-CN" } } });
    const [first, second, third, fourth] = await Promise.all([
      loadSettings(),
      loadSettings(),
      loadSettings(),
      loadSettings(),
    ]);
    expect(fetchGatewayJson).toHaveBeenCalledTimes(1);
    expect(first).toEqual(second);
    expect(second).toEqual(third);
    expect(third).toEqual(fourth);
  });
});
