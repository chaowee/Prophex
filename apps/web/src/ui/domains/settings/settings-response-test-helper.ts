import type { OutputLanguage } from "@/generated/gateway-contracts";

import type { PromptTemplateResponse, SettingsDataResponse } from "./settings-client";

/** 一份**完整**的设置响应，只把用例真正关心的那几个字段开放成参数。
 *
 *  为什么是构造器而不是各处手写对象字面量：`SettingsDataResponse` 有五个顶层块，
 *  手写几遍的话，它每加一个必填字段就要改好几处——而漏掉的那一处只会表现为一句
 *  "missing property"，看不出是夹具的问题。
 *
 *  放在这里而不是测试文件里，也是为了让别处（设置页、工作台）用同一份形状：
 *  两份互相漂移的设置夹具会让"测试通过"与"界面能跑"变成两件事。
 */
export function settingsResponse(
  overrides: {
    language?: OutputLanguage;
    /** 整块运行时事实；只在用例点名时才写（真网关可能整块不返回）。 */
    capabilities?: SettingsDataResponse["capabilities"];
  } = {},
): SettingsDataResponse {
  const response: SettingsDataResponse = {
    model: {
      provider_id: "deepseek",
      model: "deepseek-flash",
      runtime_status: "pending",
      api_key_present: false,
      api_key: null,
      available_models: [],
      error_message: null,
      last_checked_at: null,
      base_url: "https://api.deepseek.com",
      thinking_level: "off",
      output_format: "json",
    },
    chat_model: {
      model: "deepseek-flash",
      thinking_level: "high",
    },
    prompt_templates: [],
    system: {
      language: overrides.language ?? "zh-CN",
      gateway_sync_interval_seconds: 30,
    },
    workflow_defaults: {
      provider_request_timeout_seconds: 60,
      analysis_global_timeout_seconds: 600,
      queue_timeout_seconds: 300,
    },
    // 与网关的默认值同一份（那一栏的字面量与这里不同就会让"改完长什么样"的用例在错的起点上跑）。
    trading_profile: {
      risk_per_trade_percent: "5",
    },
  };
  // `capabilities` 只在用例点名时才写：真网关在不支持时可能整块不返回，而"字段缺席"这条
  // 路径必须能被夹具表达出来——**默认夹具就是那一份**（不写 capabilities）。
  if (overrides.capabilities !== undefined) {
    response.capabilities = overrides.capabilities;
  }
  return response;
}

// 设置页提示词面板的夹具。它是**只读查看器**：每个角色只有一份文本
// （`default_template`，来自网关代码），所以这里没有"已修改/默认"这对状态可造。
const chineseTemplates: PromptTemplateResponse[] = [
  {
    template_id: "technical",
    group: "core_analysis",
    title: "技术分析",
    description: "分析价格结构",
    boundary_copy: "只评估市场结构。",
    default_template: "默认技术提示词",
  },
  {
    template_id: "sentiment",
    group: "core_analysis",
    title: "情绪分析",
    description: "分析市场情绪",
    boundary_copy: "只评估情绪数据。",
    default_template: "默认情绪提示词",
  },
  {
    template_id: "chat_assistant",
    group: "chat_assistant",
    title: "会话助手（未联网）",
    description: "会话未开启联网时的完整会话助手 system prompt。",
    boundary_copy: "只读，不修改报告或画布。",
    default_template: "默认会话助手未联网提示词",
  },
  {
    template_id: "chat_assistant_web",
    group: "chat_assistant",
    title: "会话助手（联网）",
    description: "会话开启联网时的完整会话助手 system prompt。",
    boundary_copy: "只读，不修改报告或画布。",
    default_template: "默认会话助手联网提示词",
  },
];

/** 设置页专用的**完整**设置夹具：只把用例真正关心的
 * `model` / `system` / `workflow_defaults` / `capabilities` 开放成参数。 */
export function makeSettings(overrides?: {
  model?: Partial<ReturnType<typeof makeSettings>["model"]>;
  system?: Partial<ReturnType<typeof makeSettings>["system"]>;
  workflow_defaults?: Partial<ReturnType<typeof makeSettings>["workflow_defaults"]>;
  trading_profile?: Partial<ReturnType<typeof makeSettings>["trading_profile"]>;
  capabilities?: SettingsDataResponse["capabilities"];
}): SettingsDataResponse {
  const base: SettingsDataResponse = {
    model: {
      provider_id: "deepseek" as const,
      model: "deepseek-v4-pro",
      runtime_status: "pending" as const,
      api_key_present: false,
      api_key: null,
      available_models: ["deepseek-v4-pro"],
      error_message: null,
      last_checked_at: null,
      base_url: "https://api.deepseek.com",
      thinking_level: "high",
      output_format: "json" as const,
    },
    chat_model: {
      model: "deepseek-flash",
      thinking_level: "high",
    },
    prompt_templates: chineseTemplates,
    system: {
      language: "zh-CN",
      gateway_sync_interval_seconds: 30,
    },
    workflow_defaults: {
      provider_request_timeout_seconds: 30,
      analysis_global_timeout_seconds: 120,
      queue_timeout_seconds: 60,
    },
    trading_profile: {
      risk_per_trade_percent: "5",
    },
  };
  if (!overrides) return base;
  return {
    ...base,
    ...overrides,
    model: { ...base.model, ...overrides.model },
    system: { ...base.system, ...overrides.system },
    workflow_defaults: { ...base.workflow_defaults, ...overrides.workflow_defaults },
    trading_profile: { ...base.trading_profile, ...overrides.trading_profile },
  };
}
