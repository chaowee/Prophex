import { describe, expect, it } from "vitest";

import type { DeepSeekModelResponse } from "@/ui/domains/settings/settings-client";
import {
  diagnosticsModelCheck,
  modelPillFromCheck,
  modelRuntimeStateFromCheck,
  runtimeLabel,
  runtimeLabelFromDiagnostics,
  runtimePill,
} from "./settings-page-utils";

describe("modelPillFromCheck", () => {
  it("reads the structured reason instead of matching the gateway's wording", () => {
    // 实机同族缺陷：这里曾用 `detail.includes("缺少 API 密钥")`——把展示文案当接口用，
    // 措辞一改就把"没配密钥"显示成"连接失败"。
    // 网关把未配置发成 attention+api_key_missing；
    // fail 形状只出现在刷新前的过期摘要里，是同一件事，同样读作待配置。
    expect(
      modelPillFromCheck({ status: "attention", detail: "完全换过的措辞，不含那四个字", reason: "api_key_missing" })
        ?.label,
    ).toBe("待配置");
    expect(modelPillFromCheck({ status: "fail", detail: "完全换过的措辞", reason: "api_key_missing" })?.label).toBe(
      "待配置",
    );
    // 反过来：detail 里出现那四个字但 reason 不是缺密钥，不得误判成"待配置"。
    expect(modelPillFromCheck({ status: "fail", detail: "缺少 API 密钥", reason: "probe_failed" })?.label).toBe(
      "连接失败",
    );
  });

  it("keeps the existing meanings for connected, pending and unknown reasons", () => {
    expect(modelPillFromCheck({ status: "ok", detail: "d", reason: "connected" })?.label).toBe("已连接");
    expect(modelPillFromCheck({ status: "attention", detail: "d", reason: "not_probed" })?.label).toBe("模型检测中");
    // 旧响应没有 reason 字段：按"连接失败"处理，与改造前的行为一致。
    expect(modelPillFromCheck({ status: "fail", detail: "d" })?.label).toBe("连接失败");
    expect(modelPillFromCheck(null)).toBeNull();
  });

  it("declines to guess at a status word it has never seen", () => {
    // 过去这里落到最后一行 ⇒ 一个不认识的状态词被说成"连接失败"。现在它等于"无从判定"，
    // 调用方回退到持久化状态，而不是替网关下结论。
    expect(modelPillFromCheck({ status: "degraded", detail: "d" })).toBeNull();
    expect(modelRuntimeStateFromCheck({ status: "degraded" })).toBe("unknown");
  });

  it("names the fact so the sidebar and this pill read one rule", () => {
    expect(modelRuntimeStateFromCheck({ status: "ok", reason: "connected" })).toBe("connected");
    expect(modelRuntimeStateFromCheck({ status: "attention", reason: "not_probed" })).toBe("probing");
    // 未配置是 attention；缺 reason 的 attention 只是还没探测，两者不得合并。
    expect(modelRuntimeStateFromCheck({ status: "attention", reason: "api_key_missing" })).toBe("unconfigured");
    expect(modelRuntimeStateFromCheck({ status: "fail", reason: "api_key_missing" })).toBe("unconfigured");
    expect(modelRuntimeStateFromCheck({ status: "fail", reason: "probe_failed" })).toBe("failed");
  });
});

describe("diagnosticsModelCheck", () => {
  it("finds the model check and tolerates a missing summary", () => {
    const summary = {
      checks: [
        { check_id: "market_live", status: "ok", detail: "d", reason: "connected" },
        { check_id: "deepseek_model", status: "attention", detail: "d", reason: "api_key_missing" },
      ],
    };

    expect(diagnosticsModelCheck(summary)?.reason).toBe("api_key_missing");
    expect(diagnosticsModelCheck(null)).toBeNull();
  });
});

describe("runtimePill（没有诊断结论时的那句回退）", () => {
  it("「还没探测过」说成模型检测中，只有真没密钥才说待配置", () => {
    // 这一格以前把 pending 一律写成"待配置"：密钥明明存着、只是还没探过，也被说成没配置。
    expect(runtimePill(model({ runtime_status: "pending", api_key_present: true })).label).toBe("模型检测中");
    expect(runtimePill(model({ runtime_status: "pending", api_key_present: false })).label).toBe("待配置");
    expect(runtimePill(model({ runtime_status: "connected", api_key_present: true })).label).toBe("已连接");
    expect(runtimePill(model({ runtime_status: "failed", api_key_present: true })).label).toBe("连接失败");
  });

  it("不认识的状态串不替网关下「失败」这个结论", () => {
    const odd = model({ runtime_status: "degraded" as DeepSeekModelResponse["runtime_status"] });
    expect(runtimePill(odd).label).toBe("状态未知");
  });

  it("keeps sidebar labels unified and compact across settings sync and diagnostics", () => {
    expect(runtimeLabel(model({ runtime_status: "connected", api_key_present: true }))).toBe("模型状态可用");
    expect(runtimeLabel(model({ runtime_status: "pending", api_key_present: false }))).toBe("模型待配置");
    expect(runtimeLabel(model({ runtime_status: "failed", api_key_present: true }))).toBe("模型连接失败");
    expect(
      runtimeLabelFromDiagnostics({
        checks: [{ check_id: "deepseek_model", status: "ok", detail: "ok", reason: "connected" }],
      }),
    ).toBe("模型状态可用");
    expect(runtimeLabelFromDiagnostics(null)).toBeNull();
  });
});

function model(overrides: Partial<DeepSeekModelResponse>): DeepSeekModelResponse {
  return {
    provider_id: "deepseek",
    model: "deepseek-reasoner",
    runtime_status: "pending",
    api_key_present: false,
    api_key: null,
    available_models: [],
    error_message: null,
    last_checked_at: null,
    base_url: "",
    thinking_level: "high",
    output_format: "json",
    ...overrides,
  };
}
