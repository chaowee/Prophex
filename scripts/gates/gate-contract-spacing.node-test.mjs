// 间距/根字号契约：根字号固定 16px（rem 的基准）、Tailwind 不许重映射 spacing、
// 控件高度只许取令牌。
//
// 为什么单开一份：与 `gate-contract-typography` 同一条分工——`gate-contract.node-test.mjs`
// 贴着 500 行预算（`scripts/*.mjs` 的上限，由 `check-maintainability.mjs` 守），
// 而"怎么锚一段样式"共用 `gate-contract-support.mjs`。
//
// 这三条钉住间距刻度的三个回归入口：根字号由 `--rem-base` 给出（rem 的基准不跟界面字号走）、
// Tailwind 不把 spacing 桥成真 px（否则同一刻度上 `gap-2` = 2px 与 `gap-3` = 9.8px 并存，
// "数字大的反而小"）、控件高度只取令牌（写死一档就是给同族控件多造一档）。
import assert from "node:assert/strict";
import test from "node:test";

import { read, styleBlock } from "./gate-contract-support.mjs";

test("the root font size is the 16px rem base, and body text keeps its own rung", () => {
  const css = read("apps/web/src/app/styles/layout/app-shell.css");
  assert.match(
    styleBlock(css, "html"),
    /font-size:\s*var\(--rem-base\)/,
    "根字号不再取自 --rem-base：rem 的基准一旦跟着界面字号走，数字类工具类的像素值会整体偏移。",
  );
  assert.match(
    read("apps/web/src/styles/tokens.css"),
    /--rem-base:\s*16px;/,
    "--rem-base 不是 16px：改它等于把整套数字类工具类的值改一遍（那要是一次自觉的决定，并改本条）。",
  );
  // 界面正文是**另一档**：根字号回 16px 不许把正文也顶到 16px，两者也不许再合并成一条规则。
  // 锚点带上换行：注释里也写着「`html, body`」这几个字，裸 `html,` 会锚到注释上去。
  assert.doesNotMatch(
    styleBlock(css, "html,\nbody"),
    /font-size/,
    "`html, body` 那条共用规则里又出现字号了：根字号（rem 基准）与界面字号是两件事，别并回一条。",
  );
  assert.match(css, /font-size:\s*var\(--font-13\)/, "界面正文档（--font-13）不见了：根字号换成 16px 不等于正文也换。");
});

test("tailwind does not remap the spacing scale", () => {
  assert.doesNotMatch(
    read("apps/web/tailwind.config.ts"),
    /semanticTheme\.spacing/,
    "tailwind 又把 spacing 桥回去了：它只覆盖 12 个数字键、其余落回默认 rem 栈 —— 同一刻度两个体系。",
  );
  assert.doesNotMatch(
    read("apps/web/src/ui/tokens/semantic.ts"),
    /^\s*spacing:/m,
    "semantic.ts 里又出现了 spacing 桥：数字键一律走 Tailwind 默认语义（N = 4N px = --space-{4N}）。",
  );
});

test("every control height comes from the control-height tokens", () => {
  // 控件高度五档：tool 24 / dense 28 / base 30 / large 36 / touch 44。
  // 写死 `h-[NNpx]` 就是给同一族控件多造一档——26/28/30/32/34/38/40 那七档就是这么长出来的。
  // 只问**控件自己的盒子**：`[&>svg]:h-[20px]` 那类后代变体（图标尺寸）不算，先把变体前缀剥掉。
  for (const file of [
    "apps/web/src/ui/primitives/button/Button.tsx",
    "apps/web/src/ui/primitives/icon-button/IconButton.tsx",
    "apps/web/src/ui/primitives/text-input/TextInput.tsx",
    "apps/web/src/ui/primitives/select/Select.tsx",
  ]) {
    const ownClasses = read(file).replaceAll(/\[&[^\]]*\]:/g, "");
    assert.doesNotMatch(
      ownClasses,
      /\b(?:min-)?h-\[\d+px\]/,
      `${file} 里出现写死高度的控件：高度只能取 --control-height-* 档。`,
    );
  }
  // 输入框走 large 档。
  assert.match(
    styleBlock(read("apps/web/src/app/styles/settings/settings-models.css"), ".settings-input"),
    /min-height:\s*var\(--control-height-large\)/,
    ".settings-input 的高度不再取令牌：输入一族统一 large 档。",
  );
});

// 以下三条钉设置页的三个形状约定：组 = 一张有边界的卡 / 当前项 = 墨色叠加、无边框 /
// 卡内分隔线 = 底噪档。
test("the faint tier is reserved for lines inside a card", () => {
  const faintLines = [
    ["apps/web/src/app/styles/settings/settings-models.css", ".settings-page"],
    ["apps/web/src/app/styles/settings/settings-models.css", ".model-card__footer"],
  ];
  for (const [file, selector] of faintLines) {
    assert.doesNotMatch(
      styleBlock(read(file), selector),
      /border(?:-top)?:\s*1px solid var\(--surface-border\)/,
      `${file} 的 ${selector} 把"卡内/屏内"的细线提到了标准档：只许 --surface-border-faint。`,
    );
  }
});

test("every settings group is a bounded card, and its rows use the faint tier", () => {
  const cards = [
    ["apps/web/src/app/styles/settings/settings-diagnostics.css", ".settings-action-list--tools"],
    ["apps/web/src/app/styles/settings/settings-diagnostics.css", ".settings-diagnostics-list"],
    ["apps/web/src/app/styles/settings/settings-models.css", ".model-card"],
    ["apps/web/src/app/styles/settings/settings-prompts-about.css", ".prompt-editor-shell"],
  ];
  for (const [file, selector] of cards) {
    const block = styleBlock(read(file), selector);
    assert.match(
      block,
      /border:\s*1px solid var\(--surface-border\)/,
      `${file} 的 ${selector} 不再是有边界的卡：它长什么样都行，就是不能"什么都没有"。`,
    );
    assert.match(block, /border-radius:\s*var\(--radius-card\)/, `${file} 的 ${selector} 丢了卡圆角。`);
    assert.match(block, /background:\s*var\(--surface-(?:page|panel|control)\)/, `${file} 的 ${selector} 丢了白底。`);
  }
  // 卡内的分隔线只许底噪档（容器用标准线、容器内部用底噪线）。
  assert.match(
    styleBlock(read("apps/web/src/app/styles/settings/settings-diagnostics.css"), ".settings-action-row"),
    /border-bottom:\s*1px solid var\(--surface-border-faint\)/,
    "卡内的行间分隔线不在底噪档：容器用标准线、容器内部用底噪线。",
  );
});

test("the current item keeps one family across the app, and never a rail", () => {
  const rules = (file) => [...read(file).matchAll(/([^{}]*)\{([^}]*)\}/g)].map((m) => ({ selector: m[1], body: m[2] }));

  const family = rules("apps/web/src/app/styles/layout/watchlist-cards.css").find(
    (rule) =>
      rule.selector.includes(".symbol-card.is-active") && rule.selector.includes(".settings-menu__item.is-active"),
  );
  assert.ok(family, "未在 watchlist-cards.css 里找到行/卡族的当前项通式——本判据已空转。");
  assert.match(
    family.selector,
    /\.report-rail__row\.is-selected/,
    "右栏报告列表的行漂出了这条族规则：它的选中态该与自选卡逐字同形。",
  );
  assert.match(family.body, /background:\s*var\(--ink-active\)/, "行/卡族的当前项丢了墨色叠加填充。");
  assert.doesNotMatch(
    family.body,
    /border[^:]*:\s*[^;]*var\(--/,
    "行/卡族的当前项又上色边了：这条族是墨色叠加、无边框。",
  );

  const rowRules = rules("apps/web/src/app/styles/workspace/research-report.css").filter((rule) =>
    rule.selector.includes("report-rail__row"),
  );
  assert.ok(rowRules.length > 0, "报告行在 research-report.css 里一条规则都没有了——本判据已空转。");
  for (const rule of rowRules) {
    assert.doesNotMatch(
      rule.body,
      /border-left\s*:/,
      "报告行在 research-report.css 里又长出了左轨：那根品牌线是另一套语言。",
    );
  }

  const nav = rules("apps/web/src/app/styles/settings/settings-prompts-about.css").find(
    (rule) => rule.selector.includes(".prompt-editor-nav.is-active") && /background/.test(rule.body),
  );
  assert.ok(nav, "未在 settings-prompts-about.css 里找到提示词左列的当前项规则——本判据已空转。");
  assert.match(
    nav.body,
    /background:\s*var\(--ink-active\)/,
    "提示词左列的当前项不在墨色叠加那一档：它该与工作台的自选卡同一条通式。",
  );
  assert.doesNotMatch(
    nav.body,
    /border[^:]*:\s*[^;]*var\(--/,
    "提示词左列的当前项又带上了色边：它该与自选卡同一条通式。",
  );
});

// 控制栏里"从触发器落下的面板"要**从触发器落地**；
// 诊断那一列的值走等宽档。
test("the indicator panel drops from its trigger and keeps the shared padding", () => {
  const css = read("apps/web/src/app/styles/workspace/chart-controls.css");
  const selector = ".chart-panel__indicator-menu";
  const block = styleBlock(css, selector);
  assert.doesNotMatch(
    block,
    /(?:^|\s)(?:left|right):\s*var\(--space-10\)/m,
    `${selector} 又钉回面板边缘了：定位要从它的触发器来。`,
  );
  assert.match(block, /padding:\s*var\(--space-12\)/, `${selector} 的内距不在 12px 这一档。`);
  const settings = read("apps/web/src/app/styles/settings/settings-diagnostics.css");
  assert.match(
    styleBlock(settings, ".settings-diagnostics-list li em"),
    /@apply type-data-xs/,
    "诊断值不在等宽档：那一列的数字对不齐。",
  );
  // 检查项是**一行一项**的三列（名称 | 说明 | 状态）：说明列不再是 `grid-column: 1 / -1` 的整行，
  // 且首列必须有固定下限——`max-content` 逐行算，只写它会让说明的起点一列一个 x。
  assert.match(
    styleBlock(settings, ".settings-diagnostics-list li"),
    /grid-template-columns:\s*minmax\(120px,\s*max-content\) minmax\(0,\s*1fr\) auto/,
    "检查项不再是「固定首列 + 说明整栏 + 状态」三列。",
  );
  assert.doesNotMatch(
    styleBlock(settings, ".settings-diagnostics-list li em"),
    /grid-column/,
    "检查项的说明又占满整行了：那会退回「名称/状态一行 + 说明一行」的两行排法。",
  );
});
