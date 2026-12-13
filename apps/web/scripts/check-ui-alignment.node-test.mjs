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

test("keeps report PDF print styles on portrait A4 margins, two-column readings, and atomic breaks", () => {
  const printCss = readFileSync(new URL("../src/app/styles/print.css", import.meta.url), "utf8");

  assert.match(
    printCss,
    /@page\s*\{[^}]*size:\s*A4 portrait;[^}]*margin:\s*16mm 15mm;/,
    "打印纸张锁定纵向 A4 与出版级页边距",
  );
  assert.doesNotMatch(printCss, /@bottom-(?:left|right)/, "不额外注入每页页脚页码或编号盒");
  assert.match(printCss, /\.report-page__doc-no-stamp/, "打印态在报头右上角显露编号印记");
  assert.match(printCss, /\.report-page__meta-doc-no/, "打印态隐藏副标题中重复的编号前缀，避免首页副标题折行");
  assert.match(
    ruleBlock(printCss, ".report-page__readings-grid {"),
    /grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/,
    "打印态盘面读数四组切为紧凑双栏",
  );
  assert.match(
    ruleBlock(printCss, ".report-page__readings-grid > :nth-child(even) {"),
    /border-left: 1px solid var\(--surface-border-faint\)/,
    "打印态双栏读数右列带极淡纵向发丝线分隔",
  );
  assert.match(
    printCss,
    /\.report-page__rail-table thead th:last-child,\s*\.report-page__rail-table tbody td:last-child/,
    "仅右对齐表头末列与数据末列，不得把跨列分组标题推到右侧",
  );
  assert.match(printCss, /\.report-plan-block__target-table/, "目标表整体防跨页劈裂");
  assert.match(printCss, /\.report-page \.report-page__quality-fold/, "静态纸面隐藏不可点击的告警折叠条");
  assert.doesNotMatch(
    printCss,
    /\.report-narrative__chapter\s*,[\s\S]*break-inside:\s*avoid/,
    "不对整章叙事加防拆页，避免页尾大片空白",
  );
});

test("keeps desktop export commands registered across Rust handler, build manifest, and capability permissions", () => {
  const libRs = readFileSync(new URL("../../desktop/src-tauri/src/lib.rs", import.meta.url), "utf8");
  const buildRs = readFileSync(new URL("../../desktop/src-tauri/build.rs", import.meta.url), "utf8");
  const capJson = readFileSync(new URL("../../desktop/src-tauri/capabilities/default.json", import.meta.url), "utf8");

  assert.match(libRs, /fn desktop_export_pdf\b/, "lib.rs 必须注册 desktop_export_pdf 命令");
  assert.match(buildRs, /"desktop_export_pdf"/, "build.rs 的 APP_COMMANDS 必须导出 desktop_export_pdf 权限");
  assert.match(capJson, /"allow-desktop-export-pdf"/, "default.json 必须授权远端页面调用 desktop_export_pdf");

  assert.match(libRs, /fn desktop_save_text_export\b/, "lib.rs 必须注册 desktop_save_text_export 命令");
  assert.match(
    buildRs,
    /"desktop_save_text_export"/,
    "build.rs 的 APP_COMMANDS 必须导出 desktop_save_text_export 权限",
  );
  assert.match(
    capJson,
    /"allow-desktop-save-text-export"/,
    "default.json 必须授权远端页面调用 desktop_save_text_export",
  );
});
