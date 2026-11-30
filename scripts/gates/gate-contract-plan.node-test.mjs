// 门禁段 4 的一部分：**计划层词表的跨端对账**。
//
// 单开一份的原因与 `gate-contract-alignment.node-test.mjs` 相同：`gate-contract-vocab.node-test.mjs`
// 贴着 500 行预算（`.mjs` 上限），而这里钉的是另一族事实（方案不可执行的 reason、结构价位的
// 去重哨兵），不该为了它们再挤进去。
//
// 钉两件事：
// ① 网关产出的每个 `watch_only_reason`，前端 `WATCH_REASON_LABELS` 都念得出——认不出就原样
//    漏英文短语上屏（方案卡）；反向也钉：前端多出来的键是死键。
// ② 结构价位与选定方案同源的 basis 哨兵：网关侧是 `helpers.py` 的两个常量（单源声明），
// 前端 `report-plan-block.tsx` 按串相等做去重——改名不同步的表现是报告悄悄多出
//    重复行，不撒谎但难读。
import assert from "node:assert/strict";
import test from "node:test";

import { read } from "./gate-contract-support.mjs";

test("every plan watch reason stays renderable on the frontend", () => {
  // 网关三个计划生产文件产出 `watch_only_reason`：固定英文短串、`RR below {MIN_PLAN_RR}`
  // 模板，以及两个 trigger 映射函数的值。
  //
  // `position_service.py` 刻意不在对账内：它的 reason 只写进 `PositionResult.summary`
  // （提示词数据，前端从不渲染；`stop/target on the wrong side of entry` 不在前端表里
  // 是有意为之，加进表反而是死键）。
  const gwFiles = [
    "apps/gateway/src/prophex_gateway/services/deterministic/plans.py",
    "apps/gateway/src/prophex_gateway/services/deterministic/wide_plans.py",
    "apps/gateway/src/prophex_gateway/services/deterministic/plan_target.py",
  ];
  const gwSources = gwFiles.map(read);
  const joinedGw = gwSources.join("\n");

  // 形状一：`watch_only_reason=…` / `reason=…` 赋值里的字面量（含 `None if … else "…"`
  // 分支与 f-string 模板）。`rationale=` 这类近名不被这个形状匹配。
  const shapeOne = [];
  for (const source of gwSources) {
    for (const match of source.matchAll(/(?:watch_only_reason|reason)\s*=\s*\(?(?:None[^,]*?else\s+)?f?"([^"]+)"/g)) {
      shapeOne.push(match[1]);
    }
  }
  // 形状二：两个 trigger 映射函数的**值侧**。按字典字面量 `键: "值"` 逐行锚定——
  // 裸 `"…"` 会吃进函数 docstring 里的引号（那里的中文解释带 ASCII 引号）；
  // 键也有两种写法：带引号的触发状态与裸 `None`。
  // 键侧的闭集已由 `CROSS_END_VOCABULARY_MIRRORS` 的 PlanTriggerState 行钉住。
  const shapeTwo = [];
  for (const source of gwSources) {
    for (const block of source.matchAll(/def _(?:breakout|failure)_watch_reason\([\s\S]*?\}\[state\]/g)) {
      for (const entry of block[0].matchAll(/^\s*(?:"[A-Za-z_]+"|[A-Za-z_]+|None):\s*"([^"]+)"/gm)) {
        shapeTwo.push(entry[1]);
      }
    }
  }

  const isFixedShape = (literal) => /^[A-Za-z0-9_]+( [A-Za-z0-9_]+)*$/.test(literal);
  const isTemplateShape = (literal) => /^RR below \{[A-Z_]+\}$/.test(literal);
  const fixedReasons = new Set([...shapeOne, ...shapeTwo].filter(isFixedShape));
  const templateReasons = new Set([...shapeOne, ...shapeTwo].filter(isTemplateShape));

  const labels = read("apps/web/src/ui/pages/workspace/report-quality-labels.ts");
  const table = /WATCH_REASON_LABELS: Record<string, string> = \{([\s\S]*?)\n\};/.exec(labels);
  assert.ok(table, "未能定位 WATCH_REASON_LABELS —— 表被改名或搬走，这条对账已空转。");
  const frontendKeys = new Set(
    [...table[1].matchAll(/^\s*(?:"([^"]+)"|([A-Za-z_][A-Za-z0-9_]*)):\s*"/gm)].map((match) => match[1] ?? match[2]),
  );

  // 非空转守卫：抽取器退化成空集时逐条对账会恒绿——先红在这里。
  assert.ok(
    fixedReasons.size >= 14,
    `网关侧只解析出 ${fixedReasons.size} 个固定 watch reason = 正则跟不上写法了，这条正在空转。`,
  );
  assert.ok(templateReasons.size >= 1, "网关侧一个 `RR below` 模板都没解析出来 = 正则跟不上写法了。");
  assert.ok(frontendKeys.size >= 14, `前端词表只解析出 ${frontendKeys.size} 个键 = 抽取已空转。`);

  for (const reason of fixedReasons) {
    assert.ok(
      frontendKeys.has(reason),
      `网关会产出 watch reason "${reason}"，但前端 WATCH_REASON_LABELS 没有它——方案卡会原样漏英文短语。加键或改串，二选一要有意识。`,
    );
  }
  for (const key of frontendKeys) {
    assert.ok(
      joinedGw.includes(key),
      `前端 WATCH_REASON_LABELS 的键 "${key}" 在网关三个生产文件里找不到了：它是死键（网关改名或删了），同步这张表。`,
    );
  }
  // 模板类只钉两端**都存在**——逐条比对前缀会与 isTemplateShape 同义反复，等于假护栏。
  assert.ok(
    /RR below/.test(labels),
    "前端 formatWatchReason 的 `RR below` 模板正则被删了：网关的 RR 模板 reason 会原样上屏。",
  );
});

test("the structured-level dedup sentinels are spelled in one place and mirrored", () => {
  // 结构价位与**选定方案同源**时，前端按 basis **串相等**隐藏与方案块重复的行。
  // 哨兵的单源声明在 helpers.py 的两个模块常量里，前端那份字面量只是镜像。
  const helpers = read("apps/gateway/src/prophex_gateway/services/deterministic/helpers.py");
  for (const [constant, sentinel] of [
    ["OBSERVATION_ZONE_PLAN_BASIS", "execution_plan.entry_zone"],
    ["INVALIDATION_LEVEL_PLAN_BASIS", "execution_plan.invalidation_level"],
  ]) {
    assert.ok(
      helpers.includes(`${constant} = "${sentinel}"`),
      `helpers.py 里找不到 ${constant} = "${sentinel}" 的单源声明。`,
    );
    assert.equal(
      helpers.split(`"${sentinel}"`).length - 1,
      1,
      `"${sentinel}" 在 helpers.py 里出现了不止一次：哨兵又被抄成了第二份字面量，改回引用常量。`,
    );
  }
  const generated = read("apps/web/src/generated/gateway-contracts.ts");
  assert.ok(generated.includes('export const OBSERVATION_ZONE_PLAN_BASIS = "execution_plan.entry_zone";'));
  assert.ok(generated.includes('export const INVALIDATION_LEVEL_PLAN_BASIS = "execution_plan.invalidation_level";'));
  const planBlock = read("apps/web/src/ui/pages/workspace/report-plan-block.tsx");
  assert.ok(
    planBlock.includes("observation_zone_basis !== OBSERVATION_ZONE_PLAN_BASIS"),
    "前端不再按 OBSERVATION_ZONE_PLAN_BASIS 做方案派生去重。",
  );
  assert.ok(
    planBlock.includes("invalidation_level_basis !== INVALIDATION_LEVEL_PLAN_BASIS"),
    "前端不再按 INVALIDATION_LEVEL_PLAN_BASIS 做方案派生去重。",
  );
});
