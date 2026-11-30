// 门禁段 4 的一部分：跨语言的**词表对账**（网关是产出侧，前端那份是镜像）。
// 与 `gate-contract.node-test.mjs` 同属一个段、由同一条脚本一起跑；分开只是为了让两份
// 文件都在自己的行数预算内——断言的严格程度不因此打折。
import assert from "node:assert/strict";
import test from "node:test";

import { quotedNames, read, webTreeMatching } from "./gate-contract-support.mjs";

const GENERATED_CONTRACTS = "apps/web/src/generated/gateway-contracts.ts";
const SHARED_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";

test("the market data-source vocabulary is one list, spelled in one place", () => {
  const gateway = quotedNames(
    read("apps/gateway/src/prophex_gateway/models/market.py"),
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
    read("apps/gateway/src/prophex_gateway/models/common.py"),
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

const CROSS_END_VOCABULARY_MIRRORS = [
  {
    name: "ChartAssetKind",
    gateway: ["apps/gateway/src/prophex_gateway/models/chart_objects.py", /ChartAssetKind = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type ChartAssetKind =([^;]*);/],
  },
  {
    name: "ReportStatus",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /ReportStatus = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type ReportStatus =([^;]*);/],
  },
  {
    name: "SignalCategory",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /SignalCategory = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type SignalCategory =([^;]*);/],
  },
  {
    name: "SignalDirection",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /SignalDirection = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type SignalDirection =([^;]*);/],
  },
  {
    name: "SignalStrength",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /SignalStrength = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type SignalStrength =([^;]*);/],
  },
  {
    name: "PromptTemplateGroupId",
    gateway: ["apps/gateway/src/prophex_gateway/models/settings.py", /PromptTemplateGroupId = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PromptTemplateGroupId =([^;]*);/],
  },
  {
    name: "LevelKind",
    gateway: ["apps/gateway/src/prophex_gateway/models/levels.py", /LevelKind = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type MarketLevelKind =([^;]*);/],
  },
  {
    name: "PlanSetup",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanSetup = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanSetup =([^;]*);/],
  },
  {
    name: "PlanRulingState",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanRulingState = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanRulingState =([^;]*);/],
  },
  {
    name: "PlanTriggerState",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanTriggerState = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanTriggerState =([^;]*);/],
  },
  {
    name: "PlanTargetSource",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanTargetSource = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanTargetSource =([^;]*);/],
  },
  {
    name: "PlanTargetRole",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanTargetRole = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanTargetRole =([^;]*);/],
  },
  {
    name: "PlanMapAlignment",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PlanMapAlignment = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PlanMapAlignment =([^;]*);/],
  },
  {
    name: "PriceLadderRole",
    gateway: ["apps/gateway/src/prophex_gateway/models/reports.py", /PriceLadderRole = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type PriceLadderRole =([^;]*);/],
  },
  {
    name: "IndicatorId",
    gateway: ["apps/gateway/src/prophex_gateway/models/technical.py", /IndicatorId = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type IndicatorId =([^;]*);/],
  },
  {
    name: "IndicatorMode",
    gateway: ["apps/gateway/src/prophex_gateway/models/technical.py", /IndicatorMode = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type IndicatorMode =([^;]*);/],
  },
  {
    name: "IndicatorPresetId",
    gateway: ["apps/gateway/src/prophex_gateway/models/technical.py", /IndicatorPresetId = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type IndicatorPresetId =([^;]*);/],
  },
  {
    name: "WindowGapReason",
    gateway: ["apps/gateway/src/prophex_gateway/models/market_store.py", /WindowGapReason = Literal\[([^\]]*)\]/],
    frontend: [GENERATED_CONTRACTS, /export type WindowGapReason =([^;]*);/],
  },
];

test("every cross-end closed set still matches the gateway's declaration", () => {
  assert.ok(CROSS_END_VOCABULARY_MIRRORS.length >= 15);
  for (const { name, gateway, frontend } of CROSS_END_VOCABULARY_MIRRORS) {
    const back = quotedNames(read(gateway[0]), gateway[1], `网关 ${name} 的 Literal`);
    const face = quotedNames(read(frontend[0]), frontend[1], `前端 ${name} 的联合`);
    assert.ok(back.length >= 2, `${name}：网关侧只解析出 ${back.length} 个值`);
    assert.ok(face.length >= 2, `${name}：前端侧只解析出 ${face.length} 个值`);
    assert.deepEqual([...face].sort(), [...back].sort(), `${name}：两端闭集不一致。`);
  }
});

const ONE_SPELLING_ONLY = [
  {
    what: "方案裁决状态",
    pattern: /"actionable_selected"\s*\|\s*"resting_watch"/,
    declaration: GENERATED_CONTRACTS,
  },
  {
    what: "空间价位尺角色",
    pattern: /"live_price"\s*\|\s*"plan_entry"/,
    declaration: GENERATED_CONTRACTS,
  },
];

test("these vocabularies are spelled in exactly one place on the frontend", () => {
  for (const { what, pattern, declaration } of ONE_SPELLING_ONLY) {
    const inlined = webTreeMatching(pattern);
    assert.ok(inlined.scanned > 150, `只扫到 ${inlined.scanned} 个前端源文件 = 遍历方式跟不上目录形状了。`);
    assert.deepEqual(
      inlined.matched,
      [declaration],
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
    read("apps/gateway/src/prophex_gateway/models/technical.py"),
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
  const gateway = /DIGEST_UNCOVERED_SENTINEL\s*=\s*"([a-z]+)"/.exec(
    read("apps/gateway/src/prophex_gateway/models/reports.py"),
  );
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
  // 质量项的 `location` 由装配层写、由前端词表念人话。两边各写各的形状的话：
  // `final_report.summary.thesis` 这类点分串会在屏上原样露出内部名，
  // 而 `execution_plans` 又能念对——同一栏两种待遇，没有任何断言看着。
  // 这条钉两件事：装配层写的根名 ⊆ 根名表 ⊆ 前端词表的键。
  const roots = /QUALITY_LOCATION_ROOTS[^=]*=\s*\(([\s\S]*?)\n\)/.exec(
    read("apps/gateway/src/prophex_gateway/models/reports.py"),
  );
  assert.ok(roots, "未能在 models/reports.py 中定位 QUALITY_LOCATION_ROOTS");
  const declared = [...roots[1].matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  assert.ok(declared.length > 1, "根名表解析出空清单 = 正则跟不上写法了");

  const qualitySource = read("apps/gateway/src/prophex_gateway/services/report/report_quality_issues.py");
  const written = [...qualitySource.matchAll(/location="([^"]+)"/g)].map((match) => match[1].split(".")[0]);
  // 那条 f-string（`f"execution_plans.{direction}_plan..."`）另算：根名是字面量前缀。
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

  const chapterBlock = /REPORT_DIGEST_CHAPTER_KEYS[^=]*=\s*\(([\s\S]*?)\n\)/.exec(
    read("apps/gateway/src/prophex_gateway/models/reports.py"),
  );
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
