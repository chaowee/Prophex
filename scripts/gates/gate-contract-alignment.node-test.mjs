// 门禁段 4 的一部分：多周期读数的跨端词表与标签覆盖。
import assert from "node:assert/strict";
import test from "node:test";

import { quotedNames, read } from "./gate-contract-support.mjs";

const SHARED_CONSTANTS = "apps/gateway/src/prophex_gateway/contracts/shared_constants.json";
const GENERATED = "apps/web/src/generated/gateway-contracts.ts";
const LABELS = "apps/web/src/ui/pages/workspace/report-quality-labels.ts";

const MIRRORS = ["ReferenceAlignment", "AlignmentSide", "EmaTopology", "AlignmentVsMain"];

test("every multi-timeframe reading closed set matches the shared vocabulary", () => {
  const shared = JSON.parse(read(SHARED_CONSTANTS));
  const generated = read(GENERATED);
  for (const name of MIRRORS) {
    const back = shared.vocabularies[name];
    const face = quotedNames(generated, new RegExp(`export type ${name} =([^;]*);`), `前端 ${name} 的联合`);
    assert.ok(Array.isArray(back) && back.length >= 2, `shared_constants.json 缺少 ${name}`);
    assert.ok(face.length >= 2);
    assert.deepEqual([...face].sort(), [...back].sort());
  }
});

test("every reference alignment value has a frontend label", () => {
  const labels = read(LABELS);
  assert.match(labels, /const REFERENCE_ALIGNMENT_LABELS: Record<ReferenceAlignment, string> = \{/);
  const values = quotedNames(read(GENERATED), /export type ReferenceAlignment =([^;]*);/, "ReferenceAlignment");
  for (const value of values) {
    assert.match(labels, new RegExp(`^\\s*${value}:\\s*"`, "m"), `参考一致 ${value} 没有前端标签。`);
  }
});
