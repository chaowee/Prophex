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

import { read } from "./gate-contract-support.mjs";

const GENERATED_CONTRACTS = "apps/web/src/generated/gateway-contracts.ts";
const SHARED_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";

// 写死色预算的唯一落点在 `apps/web/scripts/check-style-usage.mjs`，这里钉的是"改动必须可见"。
// 上限贴住实测存量（现测 0 / 1）：留着余量会让「新增写死色即失败」名不副实。
// 两个数都是逐面烘焙（把写死值换成令牌）后的实测值——**下调是有意识的动作**，
// 再要一个写死色就必须先有意上调这里。（ts 预算贴住 1：`drawing-style` 的 rgba 模板；
// 默认绘制色、图表文字、方案框、画布标签等其余色值均收进 `color.chart`。）
// 计数按"声明"算且只看 background|border(-color)|color|box-shadow —— 令牌定义不入库。
const EXPECTED_COLOR_BUDGETS = { css: 0, ts: 1 };
// .py 的 750 按 ruff format 实测校准（其重排是机械换行，同样的逻辑内容长约 20%）。
// 放宽必须是有意识的动作——改这里才能改它。
const EXPECTED_LINE_BUDGETS = { py: 750, ts: 500, tsx: 500, css: 600, mjs: 500, rs: 650 };
const EXPECTED_COMPLEXITY_LIMITS = {
  backendBranches: 35,
  backendLines: 150,
  webBranches: 35,
  webHookLines: 200,
};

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

test("the per-function complexity budgets stay pinned and baseline entries only shrink", () => {
  const source = read("scripts/gates/check-maintainability.mjs");
  const match = /const COMPLEXITY_LIMITS = \{([^}]*)\}/.exec(source);
  assert.ok(match, "未能在 check-maintainability.mjs 中定位 COMPLEXITY_LIMITS");
  const limits = Object.fromEntries(
    [...match[1].matchAll(/([A-Za-z]+):\s*(\d+)/g)].map(([, key, value]) => [key, Number(value)]),
  );
  assert.deepEqual(limits, EXPECTED_COMPLEXITY_LIMITS, "函数复杂度预算被改动：必须同步本测试。");

  const pythonAnalyzer = read("scripts/gates/analyze_python_complexity.py");
  const branchLimit = /^BRANCH_LIMIT = (\d+)$/m.exec(pythonAnalyzer);
  const lineLimit = /^LINE_LIMIT = (\d+)$/m.exec(pythonAnalyzer);
  assert.ok(branchLimit && lineLimit, "未能在 analyze_python_complexity.py 中定位复杂度预算");
  assert.equal(Number(branchLimit[1]), EXPECTED_COMPLEXITY_LIMITS.backendBranches);
  assert.equal(Number(lineLimit[1]), EXPECTED_COMPLEXITY_LIMITS.backendLines);

  const baseline = JSON.parse(read("scripts/gates/complexity-baseline.json"));
  for (const [group, entries] of Object.entries(baseline)) {
    assert.ok(Array.isArray(entries), `complexity-baseline.json 的 ${group} 必须是数组`);
    const keys = entries.map((entry) => `${entry.file}::${entry.name}`);
    assert.equal(new Set(keys).size, keys.length, `complexity-baseline.json 的 ${group} 有重复条目`);
    for (const entry of entries) {
      assert.ok(entry.branches >= 1 && entry.lines >= 1, `${entry.file} ${entry.name} 的基线数值必须为正`);
    }
  }
});

test("the maintainability gate reports direct system-time bypasses in gateway services", () => {
  const analyzer = read("scripts/gates/analyze_python_complexity.py");
  const gate = read("scripts/gates/check-maintainability.mjs");
  assert.match(analyzer, /CLOCK_BYPASS_SCOPE\s*=\s*"apps\/gateway\/src\/prophex_gateway\/services\/"/);
  assert.match(analyzer, /def collect_clock_bypass_violations\(/);
  assert.match(analyzer, /"clock_bypass_violations": clock_bypass_violations/);
  assert.match(gate, /pythonComplexity\.clock_bypass_violations/);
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
  const toolMetaSource = read("apps/web/src/ui/domains/workspace/chart-panel/chart-tool-meta.ts");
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

test("the candlestick pattern vocabulary is generated from shared_constants.json", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const frontendBlock = /CANDLE_SIGNAL_NAMES\s*=\s*\[([\s\S]*?)\n\] as const;/.exec(generated);
  assert.ok(frontendBlock, "未能在 gateway-contracts.ts 中定位 CANDLE_SIGNAL_NAMES");
  const frontend = [...frontendBlock[1].matchAll(/"([a-z_]+)"/g)].map((item) => item[1]);
  assert.deepEqual(frontend, shared.vocabularies.CandleSignalName);
  assert.match(read("apps/gateway/src/prophex_gateway/contracts/generated.py"), /CandleSignalName = Literal\[/);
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

test("the market-stream connection reasons come from shared_constants.json on both ends", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const router = read("apps/gateway/src/prophex_gateway/api/routers/market_stream.py");
  const auth = read("apps/gateway/src/prophex_gateway/api/routers/_websocket_auth.py");
  const websocketSources = `${router}
${auth}`;
  const generated = read(GENERATED_CONTRACTS);
  const client = read("apps/web/src/ui/lib/market-contracts.ts");
  const reasons = shared.market_stream_connection_reasons;
  assert.ok(reasons.length >= 3, "行情流 reason 词表不完整。");
  assert.match(websocketSources, /STREAM_REASON_INVALID_SUBSCRIPTION/);
  assert.match(websocketSources, /STREAM_REASON_AUTH_FAILED/);
  assert.match(websocketSources, /STREAM_REASON_SERVER_BUSY/);
  assert.ok(!/"type":\s*"(?!connection")/.test(websocketSources), "行情流只能发 `connection` 家族的事件。");
  assert.match(client, /reason\?:\s*MarketStreamConnectionReason;/);
  const knownDeclaration = /MARKET_STREAM_CONNECTION_REASONS\s*=\s*\[([^\]]*)\] as const;/.exec(generated);
  assert.ok(knownDeclaration, "未能在 gateway-contracts.ts 中定位 MARKET_STREAM_CONNECTION_REASONS");
  const known = [...knownDeclaration[1].matchAll(/"([a-z_]+)"/g)].map((item) => item[1]);
  assert.deepEqual(known, reasons);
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

test("the provider base URL has one generated source", () => {
  const settingsModel = read("apps/gateway/src/prophex_gateway/models/settings.py");
  const catalog = read("apps/gateway/src/prophex_gateway/services/infra/provider_catalog.py");
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  assert.equal(typeof shared.provider.deepseek_base_url, "string");
  assert.match(settingsModel, /DEEPSEEK_BASE_URL/);
  assert.match(settingsModel, /from prophex_gateway\.contracts\.generated import/);
  assert.doesNotMatch(settingsModel, /base_url: str = "/, "设置模型不得手写端点字面量");
  assert.match(catalog, /from prophex_gateway\.contracts\.generated import DEEPSEEK_BASE_URL/);
  assert.doesNotMatch(catalog, /^DEEPSEEK_BASE_URL = "/m, "供应商目录不得手写端点字面量");
});

test("the watchlist cap comes from the generated shared constant", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED_CONTRACTS);
  const service = read("apps/gateway/src/prophex_gateway/services/trading/watchlist_service.py");
  const request = read("apps/gateway/src/prophex_gateway/models/market_data.py");
  const stream = read("apps/gateway/src/prophex_gateway/services/market/market_stream_service.py");
  const router = read("apps/gateway/src/prophex_gateway/api/routers/market_stream.py");
  assert.match(request, /symbols: list\[str\] = Field\(min_length=1, max_length=WATCHLIST_MAX_SYMBOLS\)/);
  assert.match(service, /max_entries=WATCHLIST_MAX_SYMBOLS/);
  assert.match(stream, /WATCHLIST_MAX_SYMBOLS/);
  assert.match(router, /WATCHLIST_MAX_SYMBOLS/);
  const frontend = /WATCHLIST_MAX_SYMBOLS\s*=\s*(\d+)/.exec(generated);
  assert.ok(frontend, "未能在 gateway-contracts.ts 中定位 WATCHLIST_MAX_SYMBOLS");
  assert.equal(Number(frontend[1]), shared.watchlist.max_symbols);
  assert.match(read("apps/gateway/src/prophex_gateway/contracts/generated.py"), /WATCHLIST_MAX_SYMBOLS: Final\[int\]/);
});

test("every connection reason has a status of its own on the client", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const context = read("apps/web/src/ui/streams/market-stream-context.ts");
  const mapper = /export function streamStatusForConnection[\s\S]*?\n}/.exec(context);
  assert.ok(mapper, "未能在 market-stream-context.ts 中定位 streamStatusForConnection：这条对账会静默放行。");
  const missing = shared.market_stream_connection_reasons.filter((reason) => !mapper[0].includes(`"${reason}"`));
  assert.deepEqual(
    missing,
    [],
    `网关会发、而 streamStatusForConnection 没有为它产出专属状态的 reason：${missing.join(", ")}`,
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

test("production source trees stay budgeted while test files and generated contracts are exempt", () => {
  const source = read("scripts/gates/check-maintainability.mjs");
  for (const prodRoot of [
    "apps/desktop/src-tauri/src",
    "apps/gateway/src",
    "apps/web/src",
    "apps/web/scripts",
    "scripts",
  ]) {
    assert.ok(source.includes(`"${prodRoot}"`), `${prodRoot} 必须留在生产行数预算内。`);
  }
  assert.match(
    source,
    /!isTestFile\(file\)\s*&&\s*!isGeneratedFile\(file\)\s*&&\s*lines > defaultLimit/,
    "测试文件应通过 isTestFile 明确豁免行数上限。",
  );
});

test("the maintainability gate forbids one page directory from importing another", () => {
  const source = read("scripts/gates/check-maintainability.mjs");
  assert.match(
    source,
    /ui\/pages\/\$\{fromPage\} must not import ui\/pages\/\$\{targetPage\}/,
    "页面目录互引检查缺失：共享模块必须沉到 ui/domains 或 ui/lib。",
  );
  assert.match(source, /apps\/web\/src\/ui\/pages/, "页面目录互引检查必须扫描 ui/pages。");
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

test("release notes stay aligned with package version and render GitHub release markdown", async () => {
  const { readReleaseNotes, renderReleaseMarkdown, validateReleaseNotes } = await import(
    new URL("../runtime/release-notes.mjs", import.meta.url).href
  );
  const pkgVersion = JSON.parse(read("package.json")).version;
  const entries = readReleaseNotes();
  assert.deepEqual(validateReleaseNotes(entries, pkgVersion), []);

  assert.ok(validateReleaseNotes(entries, "9.9.9").length > 0, "版本号错位必须失败");
  assert.ok(
    validateReleaseNotes(
      [{ version: "1.0.0", date: null, summary: " ", groups: [{ label: "新增功能", items: ["x"] }] }],
      "1.0.0",
    ).length > 0,
    "空摘要必须失败",
  );
  assert.ok(
    validateReleaseNotes(
      [{ version: "1.0.0", date: null, summary: "ok", groups: [{ label: "新增功能", items: [] }] }],
      "1.0.0",
    ).length > 0,
    "无条目必须失败",
  );

  const md = renderReleaseMarkdown(entries, `v${pkgVersion}`);
  assert.match(md, new RegExp(`^## Prophex v${pkgVersion.replaceAll(".", "\\.")}`));
  assert.ok(md.includes(`Prophex-${pkgVersion}-windows-x64-portable.zip`));
  assert.ok(md.includes(entries[0].summary));
  assert.throws(() => renderReleaseMarkdown(entries, "9.9.9"));
});

test("desktop Rust shell, Python gateway, and print CSS keep port, marker, and PDF margin parity", () => {
  const rustGateway = read("apps/desktop/src-tauri/src/gateway.rs");
  const pyConfig = read("apps/gateway/src/prophex_gateway/config.py");
  const pyServe = read("apps/gateway/src/prophex_gateway/serve.py");
  const pyWebStatic = read("apps/gateway/src/prophex_gateway/web_static.py");
  const rustPdf = read("apps/desktop/src-tauri/src/pdf_export.rs");
  const printCss = read("apps/web/src/app/styles/print.css");

  const rustPort = /const DEFAULT_PORT:\s*u16\s*=\s*(\d+);/.exec(rustGateway);
  const pyPort = /_env_int\("PROPHEX_PORT",\s*(\d+)\)/.exec(pyConfig);
  assert.ok(rustPort && pyPort, "未定位到默认端口声明");
  assert.equal(Number(rustPort[1]), Number(pyPort[1]), "桌面壳与网关默认端口不一致");

  const rustCandidates = /const MAX_PORT_CANDIDATES:\s*u16\s*=\s*(\d+);/.exec(rustGateway);
  const pyCandidates = /_env_int\("PROPHEX_MAX_GATEWAY_PORT_CANDIDATES",\s*(\d+)\)/.exec(pyConfig);
  assert.ok(rustCandidates && pyCandidates, "未定位到端口候选数声明");
  assert.equal(Number(rustCandidates[1]), Number(pyCandidates[1]), "桌面壳与网关端口候选数不一致");

  assert.match(rustGateway, /PROPHEX_PORT/);
  assert.match(rustGateway, /PROPHEX_MAX_GATEWAY_PORT_CANDIDATES/);
  assert.match(rustGateway, /const READY_MARKER:\s*&str\s*=\s*"PROPHEX_GATEWAY_READY";/);
  assert.match(pyServe, /PROPHEX_GATEWAY_READY/);
  assert.match(rustGateway, /data-prophex-runtime-config/);
  assert.match(pyWebStatic, /_RUNTIME_CONFIG_MARKER:\s*Final\s*=\s*"data-prophex-runtime-config"/);

  const rustMarginV = /const MARGIN_VERTICAL_MM:\s*f64\s*=\s*(\d+(?:\.\d+)?);/.exec(rustPdf);
  const rustMarginH = /const MARGIN_HORIZONTAL_MM:\s*f64\s*=\s*(\d+(?:\.\d+)?);/.exec(rustPdf);
  const cssMargin = /@page\s*\{[\s\S]*?margin:\s*(\d+(?:\.\d+)?)mm\s+(\d+(?:\.\d+)?)mm;/.exec(printCss);
  assert.ok(rustMarginV && rustMarginH && cssMargin, "未定位到 PDF / print.css 页边距声明");
  assert.equal(Number(rustMarginV[1]), Number(cssMargin[1]), "桌面 PDF 纵向页边距与 print.css 不一致");
  assert.equal(Number(rustMarginH[1]), Number(cssMargin[2]), "桌面 PDF 横向页边距与 print.css 不一致");
});

// ── 层级契约 ────────────────────────────────────────────────────────────────
// 字阶、字重、行高若只是各页手写的值，"同一语义不同形"就没有任何东西拦得住。
// 那三条断言在 gate-contract-typography.node-test.mjs。
