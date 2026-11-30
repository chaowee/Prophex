import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

/** 取某个选择器的规则体，找不到就判失败（规则被删掉时这条契约要变红，不是静默通过）。 */
function ruleBlock(css, selector) {
  const index = css.indexOf(selector);
  assert.ok(index >= 0, `规则不该消失：${selector}`);
  const start = css.indexOf("{", index);
  return css.slice(start, css.indexOf("}", start));
}

test("keeps the research dock panel fade owned by CSS", () => {
  const css = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");
  const source = readFileSync(new URL("../src/ui/pages/workspace/research-dock-frame.tsx", import.meta.url), "utf8");

  assert.match(
    ruleBlock(css, ".workspace-research-dock__panel:not([hidden]) {"),
    /animation: veil-in var\(--motion-duration-veilIn\) var\(--motion-easing-veilIn\)/,
    "研究坞页签淡入只由 CSS 承担，使用 veilIn 两档令牌",
  );
  assert.doesNotMatch(
    source,
    /parseMotionDuration|prefersReducedMotion|\.animate\(/,
    "ResearchPanel 不再叠加第二套 WAAPI 淡入",
  );
});

test("keeps the tool rail on its square tool shape", () => {
  const css = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");
  const block = ruleBlock(css, ".chart-panel__tool-rail button {");

  assert.match(block, /width: var\(--control-height-tool\)/, "工具轨宽度走 24px 工具档");
  assert.match(block, /height: var\(--control-height-tool\)/, "工具轨高度走 24px 工具档");
  assert.match(block, /border-radius: var\(--radius-tool\)/, "工具轨用 6px 工具圆角，不复用 dense 胶囊");
});

test("gives solid controls a light focus ring", () => {
  const button = readFileSync(new URL("../src/ui/primitives/button/Button.tsx", import.meta.url), "utf8");
  const baseline = readFileSync(new URL("../src/app/styles/ui-baseline.css", import.meta.url), "utf8");

  assert.match(button, /button-solid/, "solid 按钮必须带可识别的焦点样式类");
  assert.match(
    ruleBlock(baseline, "button.button-solid:focus-visible {"),
    /outline-color: var\(--background-50\)/,
    "solid 按钮的焦点环必须使用浅色，不能与黑底同色",
  );
});
