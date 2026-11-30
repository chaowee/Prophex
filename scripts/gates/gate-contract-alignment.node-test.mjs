// 门禁段 4 的一部分：多周期读数的跨端词表与标签覆盖。
import assert from "node:assert/strict";
import test from "node:test";

import { quotedNames, read } from "./gate-contract-support.mjs";

const GATEWAY = "apps/gateway/src/prophex_gateway/models/reports.py";
const GENERATED = "apps/web/src/generated/gateway-contracts.ts";
const LABELS = "apps/web/src/ui/pages/workspace/report-quality-labels.ts";

const MIRRORS = ["ReferenceAlignment", "AlignmentSide", "EmaTopology", "AlignmentVsMain"];

test("every multi-timeframe reading closed set still matches across ends", () => {
  const gateway = read(GATEWAY);
  const generated = read(GENERATED);
  for (const name of MIRRORS) {
    const back = quotedNames(gateway, new RegExp(`${name} = Literal\\[([^\\]]*)\\]`), `网关 ${name} 的 Literal`);
    const face = quotedNames(generated, new RegExp(`export type ${name} =([^;]*);`), `前端 ${name} 的联合`);
    assert.ok(back.length >= 2);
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
