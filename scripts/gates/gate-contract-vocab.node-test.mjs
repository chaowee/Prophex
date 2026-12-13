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
  extractGatewayContracts,
} from "../contracts/generate-contracts.mjs";
import { interfaceFieldNames, quotedNames, read, schemaFieldNames, webTreeMatching } from "./gate-contract-support.mjs";

const GENERATED_CONTRACTS = "apps/web/src/generated/gateway-contracts.ts";
const GENERATED_INDICATOR_CONTRACTS = "apps/web/src/generated/gateway-indicator-contracts.ts";
const GENERATED_REQUEST_CONTRACTS = "apps/web/src/generated/gateway-request-contracts.ts";
const GENERATED_RESPONSE_CONTRACTS = "apps/web/src/generated/gateway-response-contracts.ts";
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
});

test("hand-written response interfaces cover exactly the gateway response fields", () => {
  const data = gatewayContracts();
  const reportFields = [
    ...new Set([
      ...schemaFieldNames(data.response_schemas.AnalysisReport),
      ...schemaFieldNames(data.response_schemas.ReportListItem),
    ]),
  ].sort();
  assert.deepEqual(
    interfaceFieldNames(read("apps/web/src/ui/pages/workspace/report-client.ts"), "ReportRecordResponse"),
    reportFields,
    "ReportRecordResponse 与网关报告响应模型字段不一致：新增/删除字段时必须同步前端接口。",
  );
  assert.deepEqual(
    interfaceFieldNames(
      read("apps/web/src/ui/pages/workspace/recognition/recognition-client.ts"),
      "RecognitionItemResponse",
    ),
    schemaFieldNames(data.response_schemas.RecognitionItem),
    "RecognitionItemResponse 与网关识别结果模型字段不一致。",
  );
  assert.deepEqual(
    interfaceFieldNames(
      read("apps/web/src/ui/pages/workspace/recognition/recognition-client.ts"),
      "RecognitionScanPayload",
    ),
    schemaFieldNames(data.response_schemas.RecognitionScanResponse),
    "RecognitionScanPayload 与网关识别扫描响应模型字段不一致。",
  );
});

test("frontend clients consume generated request, response, and workflow contracts without hand-copied duplicates", () => {
  const taskClient = read("apps/web/src/ui/pages/workspace/task-client.ts");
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

  const reportClient = read("apps/web/src/ui/pages/workspace/report-client.ts");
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
    /import type \{ CoreWorkflowStep, RoleProfileId \} from "@\/generated\/gateway-contracts";/,
    "workflow-types.ts 必须直接从 generated/gateway-contracts 导入 CoreWorkflowStep 与 RoleProfileId。",
  );
  assert.doesNotMatch(workflowTypes, /\btype WorkflowCoreStep\b/, "workflow-types.ts 禁止手写 WorkflowCoreStep 副本。");
});

test("the market data-source vocabulary is one list, spelled in one place", () => {
  const gateway = quotedNames(
    read(`${GW_MODELS}/market.py`),
    /MarketDataSource = Literal\[([^\]]*)\]/,
    "models/market.py 的 MarketDataSource",
  );
  const frontend = quotedNames(
    read(GENERATED_CONTRACTS),
    /export type MarketDataSource = ([^;]*);/,
    "gateway-contracts.ts 的 MarketDataSource",
  );
  assert.ok(gateway.length >= 3, "网关侧解析出的来源数不对 = 正则跟不上写法了，这条已在空转。");
  assert.deepEqual(frontend, gateway, "行情数据来源两侧不一致。");

  const inlined = webTreeMatching(/"live"\s*\|\s*"cached"/);
  assert.ok(inlined.scanned > 150, `只扫到 ${inlined.scanned} 个前端源文件 = 遍历方式跟不上目录形状了。`);
  assert.deepEqual(
    inlined.matched,
    [GENERATED_CONTRACTS],
    "数据来源的联合被内联重写了：请 import `gateway-contracts.ts` 的 `MarketDataSource`。",
  );
});

test("the output-language vocabulary is one list, spelled in one place", () => {
  const gateway = quotedNames(
    read("apps/gateway/src/prophex_gateway/localization.py"),
    /OutputLanguage = Literal\[([^\]]*)\]/,
    "localization.py 的 OutputLanguage",
  );
  const frontend = quotedNames(
    read(GENERATED_CONTRACTS),
    /export type OutputLanguage = ([^;]*);/,
    "gateway-contracts.ts 的 OutputLanguage",
  );
  assert.ok(gateway.length >= 2, "网关侧解析出的语言数不对 = 正则跟不上写法了，这条已在空转。");
  assert.deepEqual(frontend, gateway, "输出语言两侧不一致。");

  const inlined = webTreeMatching(/"zh-CN"\s*\|\s*"en-US"/);
  assert.ok(inlined.scanned > 150, `只扫到 ${inlined.scanned} 个前端源文件 = 遍历方式跟不上目录形状了。`);
  assert.deepEqual(
    inlined.matched,
    [GENERATED_CONTRACTS],
    "输出语言的联合被重复声明或内联重写了：请 import `gateway-contracts.ts` 的 `OutputLanguage`。",
  );
});

test("the status-code vocabulary is one list, spelled in one place", () => {
  const gateway = quotedNames(
    read(`${GW_MODELS}/common.py`),
    /class StatusCode\(str, Enum\):([\s\S]*?)\n\n/,
    "models/common.py 的 StatusCode 枚举",
  );
  const frontend = quotedNames(
    read(GENERATED_CONTRACTS),
    /export type StatusCode =([^;]*);/,
    "gateway-contracts.ts 的 StatusCode 联合",
  );
  assert.ok(gateway.length >= 6, `枚举只解析出 ${gateway.length} 个值 = 正则已失效，这条不许绿。`);
  assert.deepEqual(frontend, gateway, "前端状态码值集与网关枚举不一致。");
});

function mirror(pyModel, pyName, tsName = pyName) {
  return {
    name: pyName,
    gateway: [`${GW_MODELS}/${pyModel}`, new RegExp(`${pyName} = Literal\\[([^\\]]*)\\]`)],
    frontend: [GENERATED_CONTRACTS, new RegExp(`export type ${tsName} =([^;]*);`)],
  };
}

const CROSS_END_VOCABULARY_MIRRORS = [
  mirror("chart_objects.py", "ChartAssetKind"),
  mirror("reports.py", "ReportStatus"),
  mirror("report_outcome.py", "ReportOutcomeStatus"),
  mirror("reports.py", "SignalCategory"),
  mirror("reports.py", "SignalDirection"),
  mirror("reports.py", "SignalStrength"),
  mirror("settings.py", "PromptTemplateGroupId"),
  mirror("tasks.py", "CoreWorkflowStep"),
  mirror("levels.py", "LevelKind", "MarketLevelKind"),
  mirror("reports.py", "PlanSetup"),
  mirror("reports.py", "PlanRulingState"),
  mirror("reports.py", "PlanTriggerState"),
  mirror("reports.py", "PlanCurrentPricingState"),
  mirror("reports.py", "PlanTargetSource"),
  mirror("reports.py", "PlanTargetRole"),
  mirror("reports.py", "PlanMapAlignment"),
  mirror("reports.py", "PriceLadderRole"),
  mirror("reports.py", "ReferenceAlignment"),
  mirror("reports.py", "AlignmentSide"),
  mirror("reports.py", "EmaTopology"),
  mirror("reports.py", "AlignmentVsMain"),
  mirror("technical.py", "IndicatorId"),
  mirror("technical.py", "IndicatorGroup"),
  mirror("technical.py", "IndicatorPane"),
  mirror("technical.py", "IndicatorMode"),
  mirror("technical.py", "IndicatorPresetId"),
  mirror("market_store.py", "WindowGapReason"),
  mirror("alerts.py", "PriceAlertSourceKind"),
  mirror("alerts.py", "PriceAlertTriggerMode"),
  mirror("alerts.py", "PriceAlertCondition"),
  mirror("alerts.py", "PriceAlertStatus"),
  mirror("recognition.py", "RecognitionCategory"),
  mirror("recognition.py", "RecognitionScale"),
  mirror("recognition.py", "RecognitionDirection"),
  mirror("recognition.py", "RecognitionState"),
  mirror("recognition.py", "RecognitionScanStatus"),
  mirror("recognition.py", "RecognitionIntrabarStatus"),
  mirror("recognition.py", "HarmonicRatioKey"),
  mirror("recognition.py", "HarmonicFamily"),
];

test("every cross-end closed set still matches the gateway's declaration", () => {
  assert.ok(CROSS_END_VOCABULARY_MIRRORS.length >= 37);
  for (const { name, gateway, frontend } of CROSS_END_VOCABULARY_MIRRORS) {
    const back = quotedNames(read(gateway[0]), gateway[1], `网关 ${name} 的 Literal`);
    const face = quotedNames(read(frontend[0]), frontend[1], `前端 ${name} 的联合`);
    assert.ok(back.length >= 2, `${name}：网关侧只解析出 ${back.length} 个值`);
    assert.ok(face.length >= 2, `${name}：前端侧只解析出 ${face.length} 个值`);
    assert.deepEqual([...face].sort(), [...back].sort(), `${name}：两端闭集不一致。`);
  }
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

test("the technical-input list is the same list, with the same sections, on both sides", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const gateway = shared.technical_inputs.map(({ key, section }) => `${key}:${section}`);
  assert.ok(gateway.length > 1, "shared_constants.json 解析出空清单");

  const constants = read("apps/web/src/ui/pages/workspace/constants.ts");
  const items = /TECHNICAL_INPUT_ITEMS[\s\S]*?=\s*\[([\s\S]*?)\n\];/.exec(constants);
  assert.ok(items, "未能在 workspace/constants.ts 中定位 TECHNICAL_INPUT_ITEMS");
  const frontend = [...items[1].matchAll(/key:\s*"([a-z_]+)",\s*\n?\s*section:\s*"([a-z_]+)"/g)].map(
    ([, key, section]) => `${key}:${section}`,
  );
  assert.ok(frontend.length > 1, "前端那份解析出空清单 = 正则跟不上写法了");

  assert.deepEqual(
    [...frontend].sort(),
    [...gateway].sort(),
    "技术输入清单与网关的装载位置不是同一批：改一端必须改另一端。",
  );
});

test("the indicator catalog stays a single 35-item source of truth across ends", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const catalogIds = shared.indicators.catalog.map((item) => item.id);
  assert.equal(catalogIds.length, 35, "统一指标目录必须包含全部 35 项标准指标。");
  const gatewayIds = quotedNames(
    read(`${GW_MODELS}/technical.py`),
    /IndicatorId = Literal\[([^\]]*)\]/,
    "models/technical.py 的 IndicatorId",
  );
  assert.deepEqual(catalogIds, gatewayIds, "shared_constants.json 与 models/technical.py 的指标顺序/集合不一致。");

  const presetTypes = shared.indicators.preset.map((item) => item.type);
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

test("the technical-input audience labels follow the prompt layer table", () => {
  const layers = read("apps/gateway/src/prophex_gateway/services/prompt_builder/persona_layers.py");
  assert.match(layers, /PromptLayer\(\s*"technical_appendix",\s*frozenset\(\{"Technical"\}\)/);
  assert.match(layers, /PromptLayer\(\s*"market_facts",\s*_everyone\(\)/);

  const generated = read(GENERATED_CONTRACTS);
  const declaration = /TECHNICAL_INPUT_AUDIENCE[^=]*=\s*\{([\s\S]*?)\};/.exec(generated);
  assert.ok(declaration, "未能在 gateway-contracts.ts 中定位 TECHNICAL_INPUT_AUDIENCE");
  const audience = Object.fromEntries(
    [...declaration[1].matchAll(/([a-z_]+):\s*"(technical|all)"/g)].map(([, key, value]) => [key, value]),
  );
  assert.deepEqual(audience, {
    technical_appendix: "technical",
    market_facts: "all",
  });
});

test("the digest sentinel is one word on both ends", () => {
  const gateway = /DIGEST_UNCOVERED_SENTINEL\s*=\s*"([a-z]+)"/.exec(read(`${GW_MODELS}/reports.py`));
  assert.ok(gateway, "未能在 models/reports.py 中定位 DIGEST_UNCOVERED_SENTINEL");
  const generated = /DIGEST_UNCOVERED_SENTINEL\s*=\s*"([a-z]+)"/.exec(read(GENERATED_CONTRACTS));
  assert.ok(generated, "未能在 gateway-contracts.ts 中定位 DIGEST_UNCOVERED_SENTINEL");
  assert.equal(generated[1], gateway[1]);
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
