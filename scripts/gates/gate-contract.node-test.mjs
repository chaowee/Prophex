// 门禁契约测试：把"预算常量"、"门禁段数"和"跨端成对的取值"钉成断言。
//
// 存在的理由：`check-style-usage.mjs` 的两项写死色预算与 `check-maintainability.mjs` 的行数预算
// 都只是脚本里的字面量，`check` 链也只是 package.json 里的一行 `&&` 串。
// 放宽其中任何一个都能让门禁悄无声息地变松；没有断言钉着的预算等于没有预算。
// 这里不判断这些数值"好不好"，只保证"改动它必须是一次可见的、有意识的决定"。
// 数值的**当前值与出处**只写在下面 `EXPECTED_*` 那几行的注释里——这里不复述一遍，
// 一个数抄第二份就必然落后一轮（是本仓的老账，本文件的标题就停在已作废的旧数上）。
import assert from "node:assert/strict";
import test from "node:test";

import {
  buildGatewayContractsSource,
  buildGatewayRequestContractsSource,
  extractGatewayContracts,
} from "../contracts/generate-contracts.mjs";
import { interfaceFieldNames, read, schemaFieldNames } from "./gate-contract-support.mjs";

const GENERATED_CONTRACTS = "apps/web/src/generated/gateway-contracts.ts";
const GENERATED_REQUEST_CONTRACTS = "apps/web/src/generated/gateway-request-contracts.ts";
const SHARED_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";

test("generated gateway contracts stay in sync with FastAPI OpenAPI and shared_constants.json", async () => {
  const data = extractGatewayContracts();
  const [expectedContracts, expectedRequests] = await Promise.all([
    buildGatewayContractsSource(data),
    buildGatewayRequestContractsSource(data),
  ]);
  const actualContracts = read(GENERATED_CONTRACTS).replace(/\r\n/g, "\n");
  assert.equal(
    actualContracts,
    expectedContracts,
    "apps/web/src/generated/gateway-contracts.ts 与后端 OpenAPI 或 shared_constants.json 不一致：请运行 pnpm run contracts:generate。",
  );
  const actualRequests = read(GENERATED_REQUEST_CONTRACTS).replace(/\r\n/g, "\n");
  assert.equal(
    actualRequests,
    expectedRequests,
    "apps/web/src/generated/gateway-request-contracts.ts 与后端 OpenAPI 请求模型不一致：请运行 pnpm run contracts:generate。",
  );
});

test("hand-written response interfaces cover exactly the gateway response fields", () => {
  const data = extractGatewayContracts();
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

test("frontend write clients consume generated request and workflow contracts without hand-copied duplicates", () => {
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

  const workflowTypes = read("apps/web/src/ui/lib/workflow-types.ts");
  assert.match(
    workflowTypes,
    /import type \{ CoreWorkflowStep, RoleProfileId \} from "@\/generated\/gateway-contracts";/,
    "workflow-types.ts 必须直接从 generated/gateway-contracts 导入 CoreWorkflowStep 与 RoleProfileId。",
  );
  assert.doesNotMatch(workflowTypes, /\btype WorkflowCoreStep\b/, "workflow-types.ts 禁止手写 WorkflowCoreStep 副本。");
});

// 写死色预算的唯一落点在 `apps/web/scripts/check-style-usage.mjs`，这里钉的是"改动必须可见"。
// 上限贴住实测存量（现测 0 / 2）：留着余量会让「新增写死色即失败」名不副实。
// 两个数都是逐面烘焙（把写死值换成令牌）后的实测值——**下调是有意识的动作**，
// 再要一个写死色就必须先有意上调这里。（ts 预算贴住 2：`drawing-style` 的默认绘制色
// 与 rgba 模板；图表文字/方案框/画布标签等其余写死色已收进 `color.chart`。）
// 计数按"声明"算且只看 background|border(-color)|color|box-shadow —— 令牌定义不入库。
const EXPECTED_COLOR_BUDGETS = { css: 0, ts: 2 };
// .py 的 750 按 ruff format 实测校准（其重排是机械换行，同样的逻辑内容长约 20%）。
// 放宽必须是有意识的动作——改这里才能改它。
const EXPECTED_LINE_BUDGETS = { py: 750, ts: 500, tsx: 500, css: 600, mjs: 500 };

test("the structural colour budgets stay at their audited values", async () => {
  const styleCheck = await import(new URL("../../apps/web/scripts/check-style-usage.mjs", import.meta.url).href);
  assert.equal(
    styleCheck.STRUCTURAL_COLOR_BUDGET,
    EXPECTED_COLOR_BUDGETS.css,
    "CSS 结构色预算被改动：降低是好事（请同时更新本测试），提高需要明确理由。",
  );
  assert.equal(styleCheck.TS_RAW_COLOR_BUDGET, EXPECTED_COLOR_BUDGETS.ts, "TS 写死色预算被改动：同上。");
});

test("the per-extension line budgets stay at their audited values", () => {
  const source = read("scripts/gates/check-maintainability.mjs");
  const match = /const defaultLimits = \{([^}]*)\}/.exec(source);
  assert.ok(match, "未能在 check-maintainability.mjs 中定位 defaultLimits");

  const limits = Object.fromEntries(
    [...match[1].matchAll(/"(\.[a-z]+)":\s*(\d+)/g)].map(([, extension, value]) => [extension.slice(1), Number(value)]),
  );
  assert.deepEqual(limits, EXPECTED_LINE_BUDGETS, "行数预算被改动：放宽它必须是一次有意识的决定，并同步更新本测试。");
});

test("the chart request cap stays in step with the gateway route's own bound", () => {
  const generated = read(GENERATED_CONTRACTS);
  const frontend = /CHART_REQUEST_MAX_LIMIT\s*=\s*(\d+)/.exec(generated);
  assert.ok(frontend, "未能在 gateway-contracts.ts 中定位 CHART_REQUEST_MAX_LIMIT");

  const marketRouter = read("apps/gateway/src/prophex_gateway/api/routers/market.py");
  const route = /"\/symbol\/\{symbol\}\/chart"[\s\S]*?le=(\d+)/.exec(marketRouter);
  assert.ok(route, "未能在 market.py 的 /symbol/{symbol}/chart 路由里定位 le=");

  assert.equal(
    Number(frontend[1]),
    Number(route[1]),
    "前端取数上限与网关路由的 le 不一致：请运行 pnpm run contracts:generate。",
  );

  const routeGe = /"\/symbol\/\{symbol\}\/chart"[\s\S]*?ge=(\d+)/.exec(marketRouter);
  assert.ok(routeGe, "未能在 market.py 的 /symbol/{symbol}/chart 路由里定位 ge=");
  const frontendMin = /CHART_REQUEST_MIN_LIMIT\s*=\s*(\d+)/.exec(generated);
  assert.ok(frontendMin, "未能在 gateway-contracts.ts 中定位 CHART_REQUEST_MIN_LIMIT");
  assert.equal(
    Number(frontendMin[1]),
    Number(routeGe[1]),
    "前端取数下界与网关路由的 ge 不一致：请运行 pnpm run contracts:generate。",
  );
});

test("the fibonacci level tables stay in step across the two languages", () => {
  const generated = read(GENERATED_CONTRACTS);
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  for (const [tsName, jsonKey] of [
    ["RETRACEMENT_LEVELS", "retracement_levels"],
    ["EXTENSION_LEVELS", "extension_levels"],
  ]) {
    const frontend = new RegExp(`${tsName}[^=]*=\\s*\\[([^\\]]*)\\]`).exec(generated);
    assert.ok(frontend, `未能在 gateway-contracts.ts 中定位 ${tsName}`);
    assert.deepEqual(
      frontend[1].split(",").map((value) => Number(value.trim())),
      shared.fibonacci[jsonKey].map((value) => Number(value)),
      `${tsName} 与 shared_constants.json 不一致。`,
    );
  }
});

test("the fan level tables stay in step across the two languages", () => {
  const generated = read(GENERATED_CONTRACTS);
  const shared = JSON.parse(read(SHARED_CONSTANTS));

  const frontendGannBlock = /GANN_SLOPE_MULTIPLIERS[\s\S]*?=\s*\[([\s\S]*?)\n\];/.exec(generated);
  assert.ok(frontendGannBlock, "未能在 gateway-contracts.ts 中定位 GANN_SLOPE_MULTIPLIERS");
  assert.deepEqual(
    [...frontendGannBlock[1].matchAll(/label:\s*"([^"]+)",\s*\n?\s*multiplier:\s*([0-9.]+)/g)].map(
      ([, label, multiplier]) => [label, Number(multiplier)],
    ),
    shared.fans.gann_slope_multipliers.map((entry) => [entry.label, Number(entry.multiplier)]),
    "GANN_SLOPE_MULTIPLIERS 与 shared_constants.json 不一致。",
  );

  const frontendFib = /FIB_FAN_LEVELS[^=]*=\s*\[([^\]]*)\]/.exec(generated);
  assert.ok(frontendFib, "未能在 gateway-contracts.ts 中定位 FIB_FAN_LEVELS");
  assert.deepEqual(
    frontendFib[1].split(",").map((value) => Number(value.trim())),
    shared.fans.fib_fan_levels.map((value) => Number(value)),
    "FIB_FAN_LEVELS 与 shared_constants.json 不一致。",
  );
});

test("the required anchor counts stay the same table on both sides", () => {
  const toolMetaSource = read("apps/web/src/ui/patterns/chart-panel/chart-tool-meta.ts");
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const gatewayCounts = shared.chart_assets.required_anchor_counts;
  const referenced = Object.fromEntries(
    [
      ...toolMetaSource.matchAll(
        /^\s*([a-z_]+):\s*\{[\s\S]*?requiredAnchors:\s*REQUIRED_ASSET_ANCHOR_COUNTS\.([a-z_]+)/gm,
      ),
    ].map(([, kind, refKind]) => [kind, refKind]),
  );
  assert.equal(
    Object.keys(referenced).length,
    Object.keys(gatewayCounts).length,
    "TOOL_META 每一项都必须引用 REQUIRED_ASSET_ANCHOR_COUNTS.<kind>。",
  );
  for (const kind of Object.keys(gatewayCounts)) {
    assert.equal(referenced[kind], kind, `TOOL_META.${kind} 的 requiredAnchors 未指向同名契约键。`);
  }
});

test("the candlestick pattern vocabulary is the same list on both sides", () => {
  const models = read("apps/gateway/src/prophex_gateway/models/technical.py");
  const gatewayBlock = /CandleSignalName = Literal\[([\s\S]*?)\n\]/.exec(models);
  assert.ok(gatewayBlock, "未能在 models/technical.py 中定位 CandleSignalName");
  const gateway = [...gatewayBlock[1].matchAll(/"([a-z_]+)"/g)].map(([, name]) => name);

  const generated = read(GENERATED_CONTRACTS);
  const frontendBlock = /CANDLE_SIGNAL_NAMES\s*=\s*\[([\s\S]*?)\n\] as const;/.exec(generated);
  assert.ok(frontendBlock, "未能在 gateway-contracts.ts 中定位 CANDLE_SIGNAL_NAMES");
  const frontend = [...frontendBlock[1].matchAll(/"([a-z_]+)"/g)].map(([, name]) => name);

  assert.ok(gateway.length > 0 && frontend.length > 0, "任一侧解析出空清单 = 正则跟不上写法了");
  assert.deepEqual(frontend, gateway, "末根形态词表两侧不一致（含顺序）。");
});

test("the settings page never offers a timeout value the gateway would reject", () => {
  const frontend = read("apps/web/src/ui/pages/settings/constants.ts");
  const gateway = read("apps/gateway/src/prophex_gateway/models/settings.py");

  const declaration = (source, anchor, label, indent) => {
    const start = source.search(anchor);
    assert.ok(start >= 0, `未能定位 ${label}`);
    const rest = source.slice(start);
    const next = rest.slice(1).search(new RegExp(`\\n[ ]{${indent}}\\S|\\n[ ]{0,${indent}}}`));
    return next < 0 ? rest : rest.slice(0, next + 1);
  };

  for (const field of [
    "queue_timeout_seconds",
    "provider_request_timeout_seconds",
    "analysis_global_timeout_seconds",
    "gateway_sync_interval_seconds",
  ]) {
    const ui = declaration(frontend, new RegExp(`\\n {2}${field}: \\{`), `设置页的 ${field}`, 2);
    const backend = declaration(gateway, new RegExp(`\\n {4}${field}: int`), `后端的 ${field}`, 4);
    assert.match(
      ui,
      new RegExp(`min:\\s*GATEWAY_FIELD_BOUNDS\\.${field}\\.min`),
      `${field} 的 min 必须直接引用 GATEWAY_FIELD_BOUNDS`,
    );
    assert.match(
      ui,
      new RegExp(`max:\\s*GATEWAY_FIELD_BOUNDS\\.${field}\\.max`),
      `${field} 的 max 必须直接引用 GATEWAY_FIELD_BOUNDS`,
    );
    const apiBounds = /ge=(\d+),\s*le=(\d+)/.exec(backend);
    assert.ok(apiBounds, `后端 ${field} 的 ge/le 解析不到。`);
  }
});

test("the default reference-timeframe table is the same table on both sides", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const block = /ANALYSIS_REFERENCE_TIMEFRAME_MAP[^=]*=\s*\{([\s\S]*?)\n\};/.exec(generated);
  assert.ok(block, "未能在 gateway-contracts.ts 中定位 ANALYSIS_REFERENCE_TIMEFRAME_MAP");
  const frontend = Object.fromEntries(
    [...block[1].matchAll(/"([0-9]+[mhdw])":\s*\[([^\]]*)\]/g)].map(([, timeframe, list]) => [
      timeframe,
      [...list.matchAll(/"([0-9]+[mhdw])"/g)].map(([, value]) => value),
    ]),
  );
  assert.deepEqual(frontend, shared.timeframes.reference_map, "默认参考周期与 shared_constants.json 不一致。");
});

test("the market-stream connection reasons are one vocabulary shared by both ends", () => {
  const router = read("apps/gateway/src/prophex_gateway/api/routers/market_stream.py");
  const generated = read(GENERATED_CONTRACTS);
  const client = read("apps/web/src/ui/lib/market-contracts.ts");

  const sent = [...router.matchAll(/"reason":\s*"([a-z_]+)"/g)].map((match) => match[1]);
  assert.ok(sent.length >= 3, "网关那侧解析出的 reason 数不对。");
  assert.ok(!/"type":\s*"(?!connection")/.test(router), "行情流只能发 `connection` 家族的事件。");
  assert.match(
    client,
    /reason\?:\s*MarketStreamConnectionReason;/,
    "market-contracts.ts 必须引用 MarketStreamConnectionReason。",
  );

  const knownDeclaration = /MARKET_STREAM_CONNECTION_REASONS\s*=\s*\[([^\]]*)\] as const;/.exec(generated);
  assert.ok(knownDeclaration, "未能在 gateway-contracts.ts 中定位 MARKET_STREAM_CONNECTION_REASONS");
  const known = [...knownDeclaration[1].matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  const unknown = sent.filter((reason) => !known.includes(reason));
  assert.deepEqual(unknown, [], `网关会发、前端不认的 connection reason：${unknown.join(", ")}`);
});

test("the rate-limit reason is one string on both ends", () => {
  const backoff = read("apps/gateway/src/prophex_gateway/services/market/refresh_backoff.py");
  const diagnostics = read("apps/web/src/ui/lib/market-diagnostics.ts");

  const emitted = /f"(binance_rate_limited_retry_after_)\{[^}]+\}s"/.exec(backoff);
  assert.ok(emitted, "网关那侧限流文案的写法变了：这条对账会静默放行。按新写法补这里，别删断言。");
  const wire = `${emitted[1]}60s`;

  const matcher = /const rateLimited =\s*\/(.+?)\/\.exec\(reason\)/s.exec(diagnostics);
  assert.ok(matcher, "前端那个限流翻译分支找不到了：这条对账会静默放行。");
  assert.ok(
    new RegExp(matcher[1]).test(wire),
    `网关发的是「${wire}」，前端的 /${matcher[1]}/ 认不出来——就是这个形状：` +
      "翻译分支永远不命中，裸 snake_case 直接落到离线卡片上；而它自己的测试写的是另一种拼法，" +
      "于是生产里死了的映射在测试里是绿的。",
  );

  for (const phrase of ["Binance region restricted (HTTP 451)", "Binance access forbidden (HTTP 403)"]) {
    assert.ok(backoff.includes(`"${phrase}"`), `refresh_backoff.py 缺少「${phrase}」`);
    assert.ok(diagnostics.includes(`"${phrase}"`), `market-diagnostics.ts 缺少「${phrase}」`);
  }
});

test("the backup suffix the doctor scans for is the storage layer's own", () => {
  // doctor 是刻意不引服务层的独立 CLI，所以它自己写了一份备份后缀（在本文件里收成一处
  // `_BACKUP_SUFFIX`）。重复是有意的，但**失配的表现是静默的**：只改存储层那一份，
  // 这条只读诊断就会说"没有备份"——而它正是排查迁移时唯一说明备份在哪的格子。
  const storage = read("apps/gateway/src/prophex_gateway/services/infra/storage_schema.py");
  const doctorSource = read("apps/gateway/src/prophex_gateway/local_control_doctor.py");
  const authority = /^\s*BACKUP_SUFFIX = "([^"]+)"/m.exec(storage);
  assert.ok(authority, "未能在 storage_schema.py 中定位 BACKUP_SUFFIX");
  const scanned = /^\s*_BACKUP_SUFFIX = "([^"]+)"/m.exec(doctorSource);
  assert.ok(scanned, "未能在 local_control_doctor.py 中定位 _BACKUP_SUFFIX");
  assert.equal(scanned[1], authority[1], "doctor 扫的备份后缀与存储层写入的不是同一个串：改一端必须改另一端。");
});

test("the provider base URL default is the catalog's own value", () => {
  // 模型字段的默认值与 `provider_catalog.DEEPSEEK_BASE_URL`（归一化与校验用的权威值）分两处写：
  // 换端点时只改一处，则回落默认值那条路径会带着旧 URL 进 `_persist`，再被
  // `normalize_base_url` 静默改写——表现是"检测 pending / 测试连接失败"而查不到根因。
  const catalog = read("apps/gateway/src/prophex_gateway/services/infra/provider_catalog.py");
  const settingsModel = read("apps/gateway/src/prophex_gateway/models/settings.py");
  const authority = /^\s*DEEPSEEK_BASE_URL = "([^"]+)"/m.exec(catalog);
  assert.ok(authority, "未能在 provider_catalog.py 中定位 DEEPSEEK_BASE_URL");
  const fieldDefault = /base_url: str = "([^"]+)"/.exec(settingsModel);
  assert.ok(fieldDefault, "未能在 models/settings.py 中定位 base_url 的默认值");
  assert.equal(fieldDefault[1], authority[1], "字段默认值与权威端点不是同一个串：改一端必须改另一端。");
});

test("the watchlist cap is one number across the two enforcing layers", () => {
  // 自选上限写了两处**真在执行**的地方（服务层写入时拒、请求模型按 `max_length` 拒）。
  // 两个界一旦分家，"加不进第 N+1 只"与"下载请求 422"就会各自指向不同的规模，
  // 而两侧的用例各核各的，全都绿。
  const service = read("apps/gateway/src/prophex_gateway/services/trading/watchlist_service.py");
  const request = read("apps/gateway/src/prophex_gateway/models/market_data.py");
  const serviceCap = /^\s*_MAX_SYMBOLS = (\d+)/m.exec(service);
  assert.ok(serviceCap, "未能在 watchlist_service.py 中定位 _MAX_SYMBOLS");
  const requestCap = /symbols: list\[str\] = Field\(min_length=1, max_length=(\d+)\)/.exec(request);
  assert.ok(requestCap, "未能在 market_data.py 中定位 MarketDownloadRequest.symbols 的 max_length");
  assert.equal(
    Number(requestCap[1]),
    Number(serviceCap[1]),
    "自选上限在服务层与请求模型上不是同一个数：改一端必须改另一端。",
  );
  // 第三个数：流订阅那一侧的同一件事（超了整条订阅被判无效），必须与另两处对着账——
  // 三处一致才谈得上"同一件事一个数"。
  const stream = read("apps/gateway/src/prophex_gateway/services/market/market_stream_service.py");
  const streamCap = /^\s*MAX_STREAM_WATCHLIST_SYMBOLS = (\d+)/m.exec(stream);
  assert.ok(streamCap, "未能在 market_stream_service.py 中定位 MAX_STREAM_WATCHLIST_SYMBOLS");
  assert.equal(
    Number(streamCap[1]),
    Number(serviceCap[1]),
    "自选上限在「流订阅」这一侧与另两处不是同一个数：改一端必须改另一端。",
  );
});

test("every connection reason the gateway can send has a status of its own on the client", () => {
  // 词表对账（上面那条）只保证"前端认得这个词"；这一条问的是"认得了之后有没有出口"——
  // 词表里收下却没有专属状态的 reason，界面只能说「REST 补洞」。
  const router = read("apps/gateway/src/prophex_gateway/api/routers/market_stream.py");
  const context = read("apps/web/src/ui/streams/market-stream-context.ts");
  const sent = [...router.matchAll(/"reason":\s*"([a-z_]+)"/g)].map((match) => match[1]);
  const mapper = /export function streamStatusForConnection[\s\S]*?\n}/.exec(context);
  assert.ok(mapper, "未能在 market-stream-context.ts 中定位 streamStatusForConnection：这条对账会静默放行。");
  const missing = sent.filter((reason) => !mapper[0].includes(`"${reason}"`));
  assert.deepEqual(
    missing,
    [],
    `网关会发、而 streamStatusForConnection 没有为它产出专属状态的 reason：${missing.join(", ")}——` +
      "那些事件会在界面里塌成一句「断开了」，理由被丢掉。",
  );
});

test("the check chain keeps every stage it is supposed to run", () => {
  const pkg = JSON.parse(read("package.json"));
  const stages = pkg.scripts.check.split("&&").map((stage) => stage.trim());
  const expectedStages = [
    "corepack pnpm run security:exceptions",
    "corepack pnpm run maintainability",
    "corepack pnpm run dependencies:consistency",
    "corepack pnpm run gate:contract",
    "corepack pnpm run gateway:lint",
    "corepack pnpm run gateway:typecheck",
    "corepack pnpm run gateway:test",
    "corepack pnpm --filter web typecheck",
    "corepack pnpm --filter web lint",
    "corepack pnpm --filter web test",
    "corepack pnpm --filter web build",
    "corepack pnpm --filter web check:typography",
    "corepack pnpm --filter web styles:test",
    "corepack pnpm run format:check",
    "corepack pnpm run gateway:format:check",
  ];
  assert.deepEqual(stages, expectedStages, "门禁链被改动：少一段就是防线变弱，多一段请同步本测试。");
});

test("the Python test tree stays inside the line budgets", () => {
  const source = read("scripts/gates/check-maintainability.mjs");
  // 测试目录与源码同受预算：没有这条，一个超预算的测试文件也可以长期存在。
  // 移出该目录等于让这条防线消失。
  assert.ok(source.includes('"apps/gateway/tests"'), "apps/gateway/tests 被移出行数预算：Python 测试将再次无人约束。");
});

test("the summariser cannot read ruff's failing line as a pass", async () => {
  // `check-log-summary.mjs` 是"代替读 600 行日志"的那张表，
  // 所以它自己的判据不能是假护栏：ruff format 不干净时打的是
  //   `2 files would be reformatted, 217 files already formatted`
  // ——**失败行里同时含成功短语**，只匹配 "already formatted" 就会把红的段印成绿。
  const { PROBES } = await import(new URL("./check-log-summary.mjs", import.meta.url).href);
  const probe = PROBES["gateway:format:check"];
  assert.equal(typeof probe, "function", "摘要器少了 gateway:format:check 探针：这段永远不会被判。");

  const dirty = probe("2 files would be reformatted, 217 files already formatted\n");
  assert.equal(dirty.ok, false, "ruff 报「待重排」却被判成通过：那张表就在替人下结论。");
  assert.match(dirty.summary, /ruff format/, "红要红得能看懂：摘要里得说是哪个工具要重排几个文件。");

  const clean = probe("219 files already formatted\n");
  assert.equal(clean.ok, true, "反方向也要钉住：干净的一行必须算通过，否则这条判据只是一路报红、谁都看不出真问题。");

  const lintProbe = PROBES.lint;
  assert.equal(lintProbe("> eslint .\n").ok, true, "eslint 零问题时只留命令行回显，必须判通过。");
  assert.equal(lintProbe("> eslint .\n\n✖ 1 problem (0 errors, 1 warning)\n").ok, false, "eslint warning 也必须拦住。");
  assert.equal(lintProbe("> eslint .\nError: Cannot find config\n").ok, false, "eslint 异常输出不得误判通过。");

  const depsProbe = PROBES["dependencies:consistency"];
  assert.equal(depsProbe("> node scripts/gates/check-dependency-consistency.mjs\n").ok, true);
  assert.equal(
    depsProbe(
      "> node scripts/gates/check-version-consistency.mjs --quiet\n  apps/web/package.json: 0.2.0（基准 0.1.0）\n",
    ).ok,
    false,
    "版本不一致打印缩进差异行时，摘要器不得误判通过。",
  );
});

// ── 层级契约 ────────────────────────────────────────────────────────────────
// 字阶、字重、行高若只是各页手写的值，"同一语义不同形"就没有任何东西拦得住。
// 那三条断言在 gate-contract-typography.node-test.mjs。
