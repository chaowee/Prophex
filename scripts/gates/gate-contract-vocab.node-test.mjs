// 门禁段 4 的一部分：跨语言的**词表对账**（网关是产出侧，前端那份是镜像）。
// 与 `gate-contract.node-test.mjs` 同属一个段、由同一条脚本一起跑；分开只是为了让两份
// 文件都在自己的行数预算内——断言的严格程度不因此打折。
import assert from "node:assert/strict";
import test from "node:test";

import {
  buildGatewayContractsSource,
  buildGatewayIndicatorContractsSource,
  buildGatewayRequestContractsSource,
  buildGatewayResponseContractsSource,
  buildPythonConstantsSource,
  extractGatewayContracts,
} from "../contracts/generate-contracts.mjs";
import { interfaceFieldNames, quotedNames, read, schemaFieldNames, webTreeMatching } from "./gate-contract-support.mjs";

const GENERATED_CONTRACTS = "apps/web/src/generated/gateway-contracts.ts";
const GENERATED_INDICATOR_CONTRACTS = "apps/web/src/generated/gateway-indicator-contracts.ts";
const GENERATED_REQUEST_CONTRACTS = "apps/web/src/generated/gateway-request-contracts.ts";
const GENERATED_RESPONSE_CONTRACTS = "apps/web/src/generated/gateway-response-contracts.ts";
const GENERATED_PYTHON_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/generated.py";
const SHARED_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";
const GW_MODELS = "apps/gateway/src/prophex_gateway/models";

let cachedGatewayContracts = null;
function gatewayContracts() {
  cachedGatewayContracts ??= extractGatewayContracts();
  return cachedGatewayContracts;
}

test("generated gateway contracts stay in sync with FastAPI OpenAPI and shared_constants.json", async () => {
  const data = gatewayContracts();
  const [expectedContracts, expectedIndicators, expectedRequests, expectedResponses] = await Promise.all([
    buildGatewayContractsSource(data),
    buildGatewayIndicatorContractsSource(data),
    buildGatewayRequestContractsSource(data),
    buildGatewayResponseContractsSource(data),
  ]);
  for (const [filePath, expected, label] of [
    [GENERATED_CONTRACTS, expectedContracts, "核心契约"],
    [GENERATED_INDICATOR_CONTRACTS, expectedIndicators, "指标目录契约"],
    [GENERATED_REQUEST_CONTRACTS, expectedRequests, "请求模型契约"],
    [GENERATED_RESPONSE_CONTRACTS, expectedResponses, "响应模型契约"],
  ]) {
    const actual = read(filePath).replace(/\r\n/g, "\n");
    assert.equal(
      actual,
      expected,
      `${filePath} 与后端 OpenAPI 或 shared_constants.json（${label}）不一致：请运行 pnpm run contracts:generate。`,
    );
  }
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  assert.equal(
    read(GENERATED_PYTHON_CONSTANTS).replace(/\r\n/g, "\n"),
    buildPythonConstantsSource({ shared }),
    `${GENERATED_PYTHON_CONSTANTS} 与 shared_constants.json 不一致：请运行 pnpm run contracts:generate。`,
  );
  assert.deepEqual(shared.vocabularies.TaskStatus, ["queued", "running", "completed", "failed", "cancelled"]);
  assert.match(
    expectedContracts,
    /export const TASK_STATUSES = \["queued", "running", "completed", "failed", "cancelled"\] as const;/,
    "TASK_STATUSES 必须来自共享 TaskStatus 词表。",
  );
});

test("frontend response types come from generated contracts without hand-copied response interfaces", () => {
  const files = [
    "apps/web/src/ui/domains/report/report-client.ts",
    "apps/web/src/ui/domains/workspace/debug-client.ts",
    "apps/web/src/ui/domains/chat/chat-types.ts",
    "apps/web/src/ui/pages/research/research-types.ts",
    "apps/web/src/ui/domains/research/research-client.ts",
    "apps/web/src/ui/domains/settings/settings-client.ts",
    "apps/web/src/ui/domains/settings/market-data-client.ts",
    "apps/web/src/ui/domains/workspace/market-client.ts",
    "apps/web/src/ui/domains/workspace/task-client.ts",
  ];
  for (const file of files) {
    const source = read(file);
    const handWritten = [...source.matchAll(/export interface (\w+Response)\b/g)].map((match) => match[1]);
    assert.deepEqual(handWritten, [], `${file} 仍有手写响应接口：${handWritten.join(", ")}`);
  }
  const reportClient = read("apps/web/src/ui/domains/report/report-client.ts");
  assert.match(
    reportClient,
    /export type ReportRecordResponse = AnalysisReport & Partial<ReportListItem>;/,
    "ReportRecordResponse 必须由生成契约组合，不得重新手写字段。",
  );
  assert.doesNotMatch(
    read("apps/web/src/ui/pages/research/research-types.ts"),
    /export interface /,
    "research-types.ts 只保留界面标签词表；响应形状必须来自生成契约。",
  );
  assert.match(
    read("apps/web/src/ui/domains/workspace/debug-client.ts"),
    /from "@\/generated\/gateway-response-contracts"/,
    "debug-client.ts 必须消费生成的响应契约。",
  );
  assert.match(
    read("apps/web/src/ui/domains/chat/chat-types.ts"),
    /ChatMessagesResponse\["items"\]\[number\]/,
    "chat-types.ts 的 UI 条目必须来自生成的 ChatMessagesResponse。",
  );
});

test("frontend clients consume generated request, response, and workflow contracts without hand-copied duplicates", () => {
  const taskClient = read("apps/web/src/ui/domains/workspace/task-client.ts");
  assert.match(
    taskClient,
    /import type \{ CreateTaskPayload \} from "@\/generated\/gateway-request-contracts";/,
    "task-client.ts 必须直接从 generated/gateway-request-contracts 导入 CreateTaskPayload。",
  );
  assert.doesNotMatch(
    taskClient,
    /\binterface CreateTaskPayload\b/,
    "task-client.ts 禁止手写 CreateTaskPayload 副本。",
  );
  assert.match(taskClient, /TASK_STATUSES/, "task-client.ts 必须引用生成的 TASK_STATUSES。");

  const alertsClient = read("apps/web/src/ui/lib/alerts-client.ts");
  assert.match(
    alertsClient,
    /import type \{ PriceAlertCreatePayload \} from "@\/generated\/gateway-request-contracts";/,
    "alerts-client.ts 必须直接从 generated/gateway-request-contracts 导入 PriceAlertCreatePayload。",
  );
  assert.doesNotMatch(
    alertsClient,
    /\binterface PriceAlertCreatePayload\b/,
    "alerts-client.ts 禁止手写 PriceAlertCreatePayload 副本。",
  );
  assert.match(
    alertsClient,
    /import type \{ PriceAlertItem \} from "@\/generated\/gateway-response-contracts";/,
    "alerts-client.ts 必须直接从 generated/gateway-response-contracts 导入 PriceAlertItem。",
  );
  assert.doesNotMatch(alertsClient, /\binterface PriceAlertItem\b/, "alerts-client.ts 禁止手写 PriceAlertItem 副本。");

  const reportClient = read("apps/web/src/ui/domains/report/report-client.ts");
  assert.match(
    reportClient,
    /from "@\/generated\/gateway-response-contracts";/,
    "report-client.ts 必须直接从 generated/gateway-response-contracts 导入自动生成响应接口。",
  );
  assert.doesNotMatch(
    reportClient,
    /\binterface (ReportPlanOutcomeResponse|PriceLadderItemResponse|ReportPositionResult)\b/,
    "report-client.ts 禁止手写已自动生成的响应接口副本。",
  );

  const workflowTypes = read("apps/web/src/ui/lib/workflow-types.ts");
  assert.match(
    workflowTypes,
    /import type \{ StageProgress, WorkflowConfig \} from "@\/generated\/gateway-response-contracts";/,
    "workflow-types.ts 必须直接从 generated/gateway-response-contracts 导入 StageProgress 与 WorkflowConfig。",
  );
  assert.doesNotMatch(workflowTypes, /\binterface (StageProgress|WorkflowConfig)\b/);
});

test("the market data-source vocabulary is generated from shared_constants.json", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const match = /export type MarketDataSource = ([^;]*);/.exec(generated);
  assert.ok(match, "未能在 gateway-contracts.ts 中定位 MarketDataSource");
  const frontend = [...match[1].matchAll(/"([a-z_]+)"/g)].map((item) => item[1]);
  assert.deepEqual(frontend, shared.vocabularies.MarketDataSource);
  assert.match(read("apps/gateway/src/prophex_gateway/contracts/generated.py"), /MarketDataSource = Literal\[/);
  assert.match(read("apps/gateway/src/prophex_gateway/models/market.py"), /MarketDataSource/);
});

test("the output-language vocabulary is generated from shared_constants.json", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const match = /export type OutputLanguage = ([^;]*);/.exec(generated);
  assert.ok(match, "未能在 gateway-contracts.ts 中定位 OutputLanguage");
  const frontend = [...match[1].matchAll(/"([a-z-]+)"/gi)].map((item) => item[1]);
  assert.deepEqual(frontend, shared.vocabularies.OutputLanguage);
  assert.match(
    read("apps/gateway/src/prophex_gateway/localization.py"),
    /from prophex_gateway\.contracts\.generated import \(?[\s\S]{0,80}OutputLanguage/,
  );
  const inlined = webTreeMatching(/"zh-CN"\s*\|\s*"en-US"/);
  assert.deepEqual(inlined.matched, [GENERATED_CONTRACTS], "输出语言的联合被重复声明或内联重写了。");
});

test("the status-code vocabulary is generated from shared_constants.json", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const frontend = [.../export type StatusCode =([^;]*);/.exec(generated)[1].matchAll(/"([a-z_]+)"/g)].map(
    (item) => item[1],
  );
  assert.deepEqual([...frontend].sort(), [...shared.vocabularies.StatusCode].sort());
  assert.match(read("apps/gateway/src/prophex_gateway/contracts/generated.py"), /class StatusCode\(str, Enum\):/);
  assert.doesNotMatch(read("apps/gateway/src/prophex_gateway/models/common.py"), /class StatusCode/);
  assert.match(
    read("apps/gateway/src/prophex_gateway/models/market.py"),
    /from prophex_gateway\.contracts\.generated import \(?[\s\S]{0,120}StatusCode/,
  );
});

test("every shared vocabulary is generated for both languages with stable coverage", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generatedTs = read(GENERATED_CONTRACTS);
  const generatedPy = read("apps/gateway/src/prophex_gateway/contracts/generated.py");
  const vocabularies = Object.entries(shared.vocabularies);
  assert.ok(vocabularies.length >= 50, `共享词表仅 ${vocabularies.length} 项 = 迁移未完成或清单被删减`);
  for (const [name, values] of vocabularies) {
    assert.ok(Array.isArray(values) && values.length > 0, `${name} 必须是非空词表`);
    assert.equal(new Set(values).size, values.length, `${name} 含重复值`);
    if (name === "StatusCode") {
      assert.match(generatedPy, /class StatusCode\(str, Enum\):/, "generated.py 缺少 StatusCode");
    } else if (name === "TaskStatus") {
      assert.match(generatedPy, /class TaskStatus\(str, Enum\):/, "generated.py 缺少 TaskStatus");
    } else {
      assert.match(generatedPy, new RegExp(`${name} = Literal\\[`), `generated.py 缺少 ${name}`);
    }
    assert.match(generatedTs, new RegExp(`export type ${name} =`), `gateway-contracts.ts 缺少 ${name}`);
  }
  assert.match(generatedPy, /AnalysisTimeframe = Literal\[/);
  assert.match(generatedPy, /PriceScale = Literal\[/);
  assert.match(generatedTs, /export type AnalysisTimeframe =/);
  assert.match(generatedTs, /export type PriceScale =/);
});

const ONE_SPELLING_ONLY = [
  ["方案裁决状态", /"actionable_selected"\s*\|\s*"resting_watch"/],
  ["空间价位尺角色", /"live_price"\s*\|\s*"plan_entry"/],
  ["画布资产类型", /"horizontal_line"\s*\|\s*"vertical_line"/],
  ["事后路径核验状态", /"not_applicable"\s*\|\s*"no_post_data"/],
  ["信号类别", /"trend"\s*\|\s*"momentum"\s*\|\s*"structure"/],
  ["提示词模板分组", /"core_analysis"\s*\|\s*"debate_and_judge"/],
  ["核心工作流步骤", /"technical"\s*\|\s*"sentiment"\s*\|\s*"debate"/],
  ["方案类型", /"range_reversion"\s*\|\s*"trend_continuation"/],
  ["方案触发状态", /"waiting"\s*\|\s*"triggered"\s*\|\s*"failed"/],
  ["方案目标来源", /"wide_structure"\s*\|\s*"reference_timeframe"/],
  ["方案目标角色", /"tp1"\s*\|\s*"tp2"\s*\|\s*"runner"/],
  ["方案周期对齐", /"aligned"\s*\|\s*"conflicted"\s*\|\s*"unknown"/],
  ["多周期对齐结论", /"aligned_bullish"\s*\|\s*"aligned_bearish"/],
  ["指标预设方案", /"balanced"\s*\|\s*"trend_breakout"/],
  ["窗口缺口理由", /"pending_fill"\s*\|\s*"beyond_upstream"/],
  ["触价提醒来源", /"canvas_asset"\s*\|\s*"report_plan"/],
  ["触价提醒条件", /"cross_any"\s*\|\s*"cross_up"/],
  ["触价提醒状态", /"armed"\s*\|\s*"paused"\s*\|\s*"triggered"/],
  ["识别大类", /"trend_channel"\s*\|\s*"sr_fib"/],
  ["识别状态", /"testing"\s*\|\s*"active"\s*\|\s*"breakout"/],
  ["谐波比值键", /"ab_xa"\s*\|\s*"bc_ab"/],
  ["谐波族名", /"gartley"\s*\|\s*"bat"\s*\|\s*"butterfly"/],
];

test("these vocabularies are spelled in exactly one place on the frontend", () => {
  assert.ok(ONE_SPELLING_ONLY.length >= 22);
  for (const [what, pattern] of ONE_SPELLING_ONLY) {
    const inlined = webTreeMatching(pattern);
    assert.ok(inlined.scanned > 150, `只扫到 ${inlined.scanned} 个前端源文件 = 遍历方式跟不上目录形状了。`);
    assert.deepEqual(
      inlined.matched,
      [GENERATED_CONTRACTS],
      `${what}的联合被重复声明或内联重写了：请 import gateway-contracts.ts 的类型。`,
    );
  }
});

test("the technical-input list is generated from shared_constants.json", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  assert.equal(shared.technical_inputs.length, 5, "技术输入清单必须保留 5 项");
  const keys = shared.technical_inputs.map((item) => item.key);
  assert.equal(new Set(keys).size, keys.length);
  for (const item of shared.technical_inputs) {
    for (const field of ["key", "section", "family", "label", "members"]) {
      assert.ok(typeof item[field] === "string" && item[field].length > 0, `${item.key} 缺少 ${field}`);
    }
  }
  const constants = read("apps/web/src/ui/pages/workspace/constants.ts");
  assert.match(constants, /TECHNICAL_INPUT_SPECS/);
  assert.doesNotMatch(constants, /key: "price_structure"/, "前端不得再手抄技术输入清单");
  const generated = read(GENERATED_CONTRACTS);
  for (const key of keys) assert.ok(generated.includes(key), `gateway-contracts.ts 缺少技术输入 ${key}`);
});

test("the indicator catalog stays a single 35-item source of truth across ends", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const catalogIds = shared.indicators.catalog.map((item) => item.id);
  assert.equal(catalogIds.length, 35, "统一指标目录必须包含全部 35 项标准指标。");
  const generatedPy = read("apps/gateway/src/prophex_gateway/contracts/generated.py");
  const block = /IndicatorId = Literal\[([\s\S]*?)\n\]/.exec(generatedPy);
  assert.ok(block, "未能在 generated.py 中定位 IndicatorId");
  const generatedIds = [...block[1].matchAll(/"([A-Za-z0-9_]+)"/g)].map((item) => item[1]);
  assert.deepEqual(catalogIds, generatedIds, "shared_constants.json 与 generated.py 的指标顺序/集合不一致。");

  const presetTypes = shared.indicators.presets.balanced.map((item) => item.type);
  assert.equal(presetTypes.length, 8, "默认方案预设必须包含 8 项正交指标。");
  for (const type of presetTypes) {
    assert.ok(catalogIds.includes(type), `默认方案引用了不在目录中的指标：${type}`);
  }
  for (const [presetKey, items] of Object.entries(shared.indicators.presets ?? {})) {
    assert.ok(Array.isArray(items) && items.length >= 4, `流派预设 ${presetKey} 至少包含 4 项正交指标。`);
    for (const entry of items) {
      assert.ok(catalogIds.includes(entry.type), `流派预设 ${presetKey} 引用了不在目录中的指标：${entry.type}`);
    }
  }
});

test("the technical-input audience labels come from the shared table and drive the prompt layers", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const layers = read("apps/gateway/src/prophex_gateway/services/prompt_builder/persona_layers.py");
  assert.match(layers, /from prophex_gateway\.contracts\.generated import TECHNICAL_INPUT_AUDIENCE/);
  assert.match(layers, /_technical_section_audience\("technical_appendix"\)/);
  assert.match(layers, /_technical_section_audience\("market_facts"\)/);
  const generated = read(GENERATED_CONTRACTS);
  const declaration = /TECHNICAL_INPUT_AUDIENCE[^=]*=\s*\{([\s\S]*?)\};/.exec(generated);
  assert.ok(declaration, "未能在 gateway-contracts.ts 中定位 TECHNICAL_INPUT_AUDIENCE");
  const audience = Object.fromEntries(
    [...declaration[1].matchAll(/([a-z_]+):\s*"(technical|all)"/g)].map(([, key, value]) => [key, value]),
  );
  assert.deepEqual(audience, shared.technical_input_audience);
});

test("the digest sentinel is one word on both ends", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const sentinel = shared.sentinels.digest_uncovered;
  const generated = read(GENERATED_CONTRACTS);
  assert.ok(generated.includes(`DIGEST_UNCOVERED_SENTINEL = ${JSON.stringify(sentinel)}`));
  const generatedPy = read("apps/gateway/src/prophex_gateway/contracts/generated.py");
  assert.ok(generatedPy.includes(`DIGEST_UNCOVERED_SENTINEL: Final[str] = ${JSON.stringify(sentinel)}`));
  assert.match(
    read("apps/web/src/ui/pages/workspace/report-page-sections.tsx"),
    /DIGEST_UNCOVERED_SENTINEL/,
    "report-page-sections.tsx 必须使用 DIGEST_UNCOVERED_SENTINEL。",
  );
});

test("every quality-issue location the assembler writes is renderable on the frontend", () => {
  const roots = /QUALITY_LOCATION_ROOTS[^=]*=\s*\(([\s\S]*?)\n\)/.exec(read(`${GW_MODELS}/reports.py`));
  assert.ok(roots, "未能在 models/reports.py 中定位 QUALITY_LOCATION_ROOTS");
  const declared = [...roots[1].matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  assert.ok(declared.length > 1, "根名表解析出空清单 = 正则跟不上写法了");

  const qualitySource = read("apps/gateway/src/prophex_gateway/services/report/report_quality_issues.py");
  const written = [...qualitySource.matchAll(/location="([^"]+)"/g)].map((match) => match[1].split(".")[0]);
  const fstringRoots = [...qualitySource.matchAll(/location=f"([^"{]+)/g)].map((match) => match[1].split(".")[0]);
  assert.ok(written.length > 0, "装配层一个 location 都没解析出来 = 正则跟不上写法了");
  for (const root of [...written, ...fstringRoots]) {
    assert.ok(declared.includes(root), `装配层写了 location="${root}"，但它不在 QUALITY_LOCATION_ROOTS 里。`);
  }

  const labels = read("apps/web/src/ui/pages/workspace/report-quality-labels.ts");
  const table = /REPORT_SLOT_LABELS[\s\S]*?=\s*\{([\s\S]*?)\n\};/.exec(labels);
  assert.ok(table, "未能在 report-quality-labels.ts 中定位 REPORT_SLOT_LABELS");
  const keys = new Set([...table[1].matchAll(/^\s*([a-z_]+):\s*"/gm)].map((match) => match[1]));
  assert.ok(keys.size > 1, "前端词表解析出空清单 = 正则跟不上写法了");
  for (const root of declared) {
    assert.ok(keys.has(root), `根名 ${root} 在前端词表里没有条目——屏上会原样露内部名。`);
  }
});

test("the signal indicator ids and digest chapter keys stay in step across ends", () => {
  const ids = /SIGNAL_INDICATOR_IDS[^=]*=\s*\(([\s\S]*?)\n\)/.exec(
    read("apps/gateway/src/prophex_gateway/services/technical/signal_event_service.py"),
  );
  assert.ok(ids, "未能在 signal_event_service.py 中定位 SIGNAL_INDICATOR_IDS");
  const gatewayIds = [...ids[1].matchAll(/"([a-z_0-9]+)"/g)].map((match) => match[1]);
  assert.ok(gatewayIds.length > 8, "指标闭集解析出空清单 = 正则跟不上写法了");

  const labels = read("apps/web/src/ui/lib/presentation.ts");
  const table = /SIGNAL_INDICATOR_LABELS[\s\S]*?=\s*\{([\s\S]*?)\n\};/.exec(labels);
  assert.ok(table, "未能在 presentation.ts 中定位 SIGNAL_INDICATOR_LABELS");
  const keys = new Set([...table[1].matchAll(/^\s*([a-z_0-9]+):\s*"/gm)].map((match) => match[1]));
  assert.ok(keys.size > 8, "前端指标词表解析出空清单 = 正则跟不上写法了");
  for (const id of gatewayIds) {
    assert.ok(keys.has(id), `信号层会产出 indicator="${id}"，但前端词表没有它——「关键读数」会露英文 id。`);
  }

  const chapterBlock = /REPORT_DIGEST_CHAPTER_KEYS[^=]*=\s*\(([\s\S]*?)\n\)/.exec(read(`${GW_MODELS}/reports.py`));
  assert.ok(chapterBlock, "未能在 models/reports.py 中定位 REPORT_DIGEST_CHAPTER_KEYS");
  const gatewayChapters = [...chapterBlock[1].matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  assert.equal(gatewayChapters.length, 4, "四章报告契约必须声明 4 个章节键");
  const sectionsSource = read("apps/web/src/ui/pages/workspace/report-page-sections.tsx");
  for (const chapter of gatewayChapters) {
    assert.ok(
      sectionsSource.includes(`"${chapter}"`) || sectionsSource.includes(`digest.${chapter}`),
      `report-page-sections.tsx 未渲染章节 ${chapter}`,
    );
  }
});
