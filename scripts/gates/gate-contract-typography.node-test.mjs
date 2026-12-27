// 层级契约：字阶恰为七档、数值的 tabular
// 配方只定义一次、四处标签↔值同形。
//
// 为什么单开一份：`gate-contract.node-test.mjs` 已贴着 500 行预算（`scripts/*.mjs` 的上限，
// 由 `check-maintainability.mjs` 守，数值被 gate-contract 钉住）。断言分文件放、
// "怎么锚一段样式"的动作共用 `gate-contract-support.mjs`——与 `gate-contract-vocab.node-test.mjs`
// 同一条分工。这三条只管前端样式文件，与跨端词表无关。
import assert from "node:assert/strict";
import test from "node:test";

import { read, styleBlock } from "./gate-contract-support.mjs";

test("the type ladder has exactly the audited steps", () => {
  // 真源是 `typography.css`：尺寸↔类名的对应没有第二份。
  // 七档 11 / 12 / 13 / 14 / 15 / 16 / 18：每档有名分——12=事件/键值等元信息、
  // 14=进行中与强调正文、15=提醒卡标题。
  const css = read("apps/web/src/app/styles/typography.css");
  const steps = [...css.matchAll(/font-size:\s*var\(--font-([0-9]+)\)/g)].map(([, step]) => step);
  assert.deepEqual(
    [...new Set(steps)].sort(),
    ["11", "12", "13", "14", "15", "16", "18"],
    "字阶档位被改动：加档/改档都要同步本测试。",
  );
  assert.doesNotMatch(css, /font-size:\s*[0-9]/, "字阶文件里出现裸字号：档位只能从 --font-* 来。");
  assert.doesNotMatch(css, /font-weight:\s*[0-9]/, "字阶文件里出现裸字重：字重只能从 --weight-* 来。");
  assert.doesNotMatch(css, /line-height:\s*[0-9.]/, "字阶文件里出现裸行高：行高只能从 --leading-* 来。");
});

test("numeric values carry one numeric recipe", () => {
  // 数值列的对齐由 tabular-nums 承担，且只在 `.type-data-*` 定义一次；字体族不再在此处另选
  // （对齐 DS-Bot 的单族语言——全栈 sans、逐字核实零等宽声明；等宽保留给 debug
  // 面板的机器原话那一处）。tabular 被删掉，各处数值就悄悄回到比例数字（列与列对不齐）；
  // 谁在数值上再写一次 font-family，就把"数字换脸"的旧病带回来。
  const css = read("apps/web/src/app/styles/typography.css");
  for (const selector of ["@utility type-data-xs", "@utility type-data-md"]) {
    const block = styleBlock(css, selector);
    assert.match(block, /font-variant-numeric:\s*tabular-nums/, `${selector} 掉了等宽数字：数值列会跳。`);
    assert.doesNotMatch(block, /font-family/, `${selector} 里又出现了 font-family：字体族全栈只有一份，数值档不另选。`);
  }
});

test("every label↔value pair keeps the same recipe", () => {
  // 标签淡、值深——每对内部同一套。任一处反转回来（标签比值更重）本用例即红。
  // 事实条那一对随正文搬到了 `report-page.css`，
  // 判据跟着规则走——路径变了但配方不变，这里钉的始终是"配方"。
  // 报告内容全 13：报告的两对标签/值都 13/400，靠颜色分开；其余两对仍是
  // 标签 11/500 + 值 13/500。
  const pairs = [
    [
      "apps/web/src/app/styles/workspace/report-page.css",
      ".report-rail__facts dt",
      ".report-rail__facts dd",
      "type-body-md",
      "type-data-md",
    ],
    [
      "apps/web/src/app/styles/workspace/research-report.css",
      ".analysis-support-row__label",
      ".analysis-support-row__value",
      "type-label-sm",
      "type-label-md",
    ],
    [
      "apps/web/src/app/styles/workspace/report-page.css",
      ".report-page__level-rows dt",
      ".report-page__level-rows dd",
      "type-body-md",
      "type-data-md",
    ],
    [
      "apps/web/src/app/styles/settings/settings-diagnostics.css",
      ".settings-inspector-row strong",
      ".settings-inspector-row__value",
      "type-label-sm",
      "type-label-md",
    ],
  ];
  for (const [file, labelSelector, valueSelector, labelRecipe, valueRecipe] of pairs) {
    const css = read(file);
    const label = styleBlock(css, labelSelector);
    const value = styleBlock(css, valueSelector);
    assert.match(
      label,
      new RegExp(`@apply ${labelRecipe}`),
      `${file} 的 ${labelSelector} 不在"标签一档"（${labelRecipe}）。`,
    );
    assert.match(
      value,
      new RegExp(`@apply ${valueRecipe}`),
      `${file} 的 ${valueSelector} 不在"值一档"（${valueRecipe}）——标签比值大/重就是层级反了。`,
    );
    for (const block of [label, value]) {
      assert.match(block, /color:\s*var\(--(?:light-)?text/, `${file} 这一对缺文字色：深浅只能来自这两档令牌。`);
    }
  }
});
