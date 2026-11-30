// 门禁段 4 的一部分：目标周期与参考集的跨端单源对账。
import assert from "node:assert/strict";
import test from "node:test";

import { quotedNames, read } from "./gate-contract-support.mjs";

const GENERATED = "apps/web/src/generated/gateway-contracts.ts";
const SHARED = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";
const GATEWAY_TASKS = "apps/gateway/src/prophex_gateway/models/tasks.py";

const parseObjectiveMap = (source, label) => {
  const block = new RegExp(`${label}[^=]*=\\s*\\{([\\s\\S]*?)\\n\\}`).exec(source);
  assert.ok(block, `未能在源码中定位 ${label}`);
  return Object.fromEntries(
    [...block[1].matchAll(/"([0-9]+[mhdw])":\s*(?:"([0-9]+[mhdw])"|null|None)/g)].map(([, timeframe, value]) => [
      timeframe,
      value ?? null,
    ]),
  );
};

test("the default objective-timeframe table is the same table on both sides", () => {
  const frontend = parseObjectiveMap(read(GENERATED), "ANALYSIS_OBJECTIVE_TIMEFRAME_MAP");
  const shared = JSON.parse(read(SHARED));
  assert.ok(Object.keys(frontend).length >= 11);
  assert.deepEqual(frontend, shared.timeframes.objective_map);
});

test("the timeframe order behind objective level is the same on both ends", () => {
  const gateway = quotedNames(
    read(GATEWAY_TASKS),
    /AnalysisTimeframe = Literal\[([^\]]*)\]/,
    "models/tasks.py 的 AnalysisTimeframe",
  );
  const shared = JSON.parse(read(SHARED));
  const generated = quotedNames(
    read(GENERATED),
    /ANALYSIS_TIMEFRAMES\s*=\s*\[([^\]]*)\] as const;/,
    "gateway-contracts.ts 的 ANALYSIS_TIMEFRAMES",
  );
  assert.deepEqual(shared.timeframes.order, gateway);
  assert.deepEqual(generated, gateway);
  assert.match(
    read("apps/web/src/ui/pages/workspace/constants.ts"),
    /ANALYSIS_TIMEFRAMES\.map/,
    "workspace/constants.ts 必须直接从 ANALYSIS_TIMEFRAMES 派生 TIMEFRAME_OPTIONS。",
  );
});

test("every objective level is inside that scale's reference set", () => {
  const shared = JSON.parse(read(SHARED));
  const objectives = shared.timeframes.objective_map;
  const references = shared.timeframes.reference_map;
  assert.ok(Object.keys(references).length >= 11);
  for (const [timeframe, objective] of Object.entries(objectives)) {
    if (objective === null) continue;
    assert.ok(references[timeframe], `${timeframe} 没有参考集`);
    assert.ok(
      references[timeframe].includes(objective),
      `${timeframe} 的目标周期 ${objective} 不在参考集 ${references[timeframe].join("/")} 里。`,
    );
  }
});
