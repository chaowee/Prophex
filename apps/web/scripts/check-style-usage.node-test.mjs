import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  analyzeCss,
  analyzeDuplicateSelectors,
  analyzeSourceRawColorBudget,
  analyzeSourceRawColors,
  analyzeStructuralColorBudget,
  analyzeStructuralColors,
} from "./check-style-usage.mjs";

test("keeps a single selected-state language inside the chart panel", () => {
  // 图表区只容一种"选中"语言：周期药丸是 Button variant="solid"（黑底白字），
  // 不是"强调色文字 + 浅底"。契约：手写控件里只剩工具轨道有选中规则，
  // 且它必须复用胶囊族那一组令牌（黑底白字）——一旦有人写回强调色浅底、
  // 或把行/卡族那套白卡搬到图表区的胶囊上，这条就变红。
  const css = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");
  const selectedRules = [...css.matchAll(/\.chart-panel__[^{]*is-active[^{]*\{[^}]*\}/g)].map((match) => match[0]);

  assert.ok(selectedRules.length > 0, "图表区的选中态规则不该消失");
  for (const rule of selectedRules) {
    assert.match(rule, /--btn-solid-/, `选中态必须复用胶囊族那组令牌（黑底白字）：${rule}`);
    assert.doesNotMatch(rule, /--accent-brand|--surface-control/, `选中态不得用强调色文字或行/卡族那套白卡：${rule}`);
  }
});

test("keeps analysis workbench cards on the shared page surface without bespoke step-chip rules", () => {
  const controlsCss = readFileSync(
    new URL("../src/app/styles/workspace/analysis-controls.css", import.meta.url),
    "utf8",
  );
  const reportCss = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");

  assert.doesNotMatch(controlsCss, /\.analysis-step\b/, "分析面板动作统一走 Button 基元，不再保留手写步骤芯片规则");
  assert.match(
    ruleBlock(reportCss, ".workspace-research-dock .analysis-toolbar__group {"),
    /background:\s*var\(--surface-page\)/,
    "分析分组卡片与右栏方案投影卡共用同一张 --surface-page 白底表面",
  );
  assert.doesNotMatch(
    reportCss,
    /\.analysis-completed-card\b/,
    "分析面板不残留最新完成报告卡片样式，完成后直接切往报告页签呈现",
  );
});

/** 取某个选择器的规则体，找不到就判失败（规则被删掉时这条契约要变红，不是静默通过）。 */
function ruleBlock(css, selector) {
  const index = css.indexOf(selector);
  assert.ok(index >= 0, `规则不该消失：${selector}`);
  const start = css.indexOf("{", index);
  return css.slice(start, css.indexOf("}", start));
}

/** 取规则体里某条声明的值（去空白）；没有这条声明就返回 null，由调用方判它该不该存在。 */
function declaration(block, property) {
  const match = new RegExp(`(^|\\n)\\s*${property}\\s*:\\s*([^;\\n]+)`, "i").exec(block);
  return match ? match[2].trim() : null;
}

test("gives the overflowing rows their own scrollbar band instead of hiding it", () => {
  // 命令条的命令组与工具轨都允许滚动：细滚动条不带自己的带子就会压在按钮下沿上（命令组），
  // `overflow-y: auto` 也会把 `overflow-x` 计算成 auto，让 30px 按钮横向溢出、
  // 工具轨里再长出一条横向滚动条。契约：命令组留出滚动条带子，工具轨横向直接 hidden。
  const css = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");

  assert.match(ruleBlock(css, ".chart-panel__command-group {"), /padding-bottom:/, "命令组要给横向滚动条留出带子");
  assert.match(ruleBlock(css, ".chart-panel__tool-rail {"), /overflow-x: hidden/, "工具轨永远是单列，横向不得滚动");
});

test("keeps the analysis footer pinned and the sidebar feedback row in a fixed slot", () => {
  // 「插入内容推动已有控件」这一族：分析进度行不得把「开始分析」推走，状态提示不得压缩自选列表。
  // 契约：底部按钮行粘底（底色必须与 dock 一致，否则滚动内容会从下面透出来），
  // 侧栏反馈行仍是常驻固定高度槽位——出现与消失都不再改变其它控件的位置。
  // 分析顶部告警槽已退役：动作错误改由全局通知承担，不再占工具栏上方的高度。
  const report = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");
  const layout = readFileSync(new URL("../src/app/styles/layout/app-shell.css", import.meta.url), "utf8");
  const footer = ruleBlock(report, ".workspace-research-dock .analysis-toolbar__footer {");

  assert.match(footer, /position: sticky/, "分析面板的底部按钮行必须粘底，否则进度行一出现就被推走");
  assert.match(footer, /background: var\(--surface-content\)/, "粘底行必须有与 dock 相同的底色，否则滚动内容会透出来");
  assert.match(ruleBlock(layout, ".sidebar__feedback-slot {"), /min-height:/, "侧栏提示必须是固定高度槽位");
});

test("keeps the market quote in a fixed layout slot", () => {
  // 换标的时价格先变成 `--`：现价列若按内容自适应，左右两个 fr 列会重分配，
  // 价格与周期药丸就会左右摇摆。现价槽必须是固定宽度，且由令牌发出。
  const css = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");
  const tokens = readFileSync(new URL("../src/styles/tokens.css", import.meta.url), "utf8");
  const block = ruleBlock(css, ".market-toolbar {").replace(/\s+/g, " ");

  assert.match(tokens, /--market-quote-width:/, "现价槽宽度必须由生成器从 layout 令牌发出");
  assert.match(
    block,
    /grid-template-columns: minmax\(112px, 0\.8fr\) minmax\(var\(--market-quote-width\), max-content\) minmax\(0, 1\.6fr\)/,
    "现价列必须是固定槽；退回 auto 会让价格位数决定左右列宽",
  );
});

test("keeps the analysis action stack on a stable full-width track", () => {
  // 提示文案的字数不能决定「开始分析」的宽度/位置：
  // 动作区是满宽单列网格，按钮右缘钉在轨道末端，提示只占自己那一行。
  const controls = readFileSync(new URL("../src/app/styles/workspace/analysis-controls.css", import.meta.url), "utf8");
  const layout = readFileSync(new URL("../src/app/styles/layout/watchlist-cards.css", import.meta.url), "utf8");
  const report = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");
  const declarations = controls.match(/\.analysis-workbench__actions\s*\{/g) ?? [];

  assert.equal(declarations.length, 1, "动作区只许有一处声明（第二处会静默覆盖这一处）");
  const block = ruleBlock(controls, ".analysis-workbench__actions {");
  assert.match(block, /width: 100%/, "动作区必须占满 footer，否则轨道宽度会被提示文案撑开");
  assert.match(block, /grid-template-columns: minmax\(0, 1fr\)/, "单列必须显式满宽，隐式 auto 轨道会按提示宽度收缩");
  assert.match(block, /justify-items: end/, "按钮必须右对齐到轨道末端");
  assert.doesNotMatch(layout, /\.analysis-workbench__actions/, "动作区不得回到侧栏卡片的共用 flex 组");
  assert.doesNotMatch(report, /\.analysis-workbench__actions/, "动作区不得再在 research-report 里写第二份");
});

test("reserves a stable scrollbar gutter in the research dock", () => {
  // 内容高度跨过阈值时滚动条出现/消失，不能把整块右栏横移。
  const css = readFileSync(new URL("../src/app/styles/workspace/research-dock.css", import.meta.url), "utf8");

  assert.match(
    ruleBlock(css, ".workspace-research-dock__body {"),
    /scrollbar-gutter: stable/,
    "右栏滚动容器必须预留滚动条槽位",
  );
});

test("keeps the adaptive chat rail and panel on tokens without shadow", () => {
  // 会话面板是右栏的宽度档，不是覆盖式抽屉。宽度的唯一来源是令牌；
  // 面板是流内容器（无影），消息区与会话库各自预留滚动条槽位。
  const tokens = readFileSync(new URL("../src/styles/tokens.css", import.meta.url), "utf8");
  const layout = readFileSync(new URL("../src/app/styles/workspace/chart-foundation.css", import.meta.url), "utf8");
  const workbench = readFileSync(new URL("../src/app/styles/workspace/research-dock.css", import.meta.url), "utf8");
  const panel = readFileSync(new URL("../src/app/styles/chat-panel.css", import.meta.url), "utf8");
  const chat = readFileSync(new URL("../src/app/styles/chat.css", import.meta.url), "utf8");
  const baseline = readFileSync(new URL("../src/app/styles/ui-baseline.css", import.meta.url), "utf8");

  assert.match(tokens, /--chat-panel-width: 680px;/, "会话面板宽度必须由生成器从 layout 令牌发出");
  assert.match(tokens, /--chat-session-tab-min-width: 92px;/, "页签最小宽度走 layout 令牌");
  assert.match(tokens, /--chat-session-tab-max-width: 170px;/, "页签最大宽度走 layout 令牌");
  assert.match(tokens, /--chat-reference-picker-max-height: 280px;/, "引用选择器高度走 layout 令牌");
  assert.match(tokens, /--breakpoint-desktop: 1200px;/, "桌面断点适配 1080p@125%/150% 缩放视口，不产生常驻横向滚动条");
  assert.match(
    ruleBlock(layout, ".workspace-layout {"),
    /display: flex/,
    "画布与右栏必须是 flex：右栏换宽时画布吃剩余宽度",
  );
  const dock = ruleBlock(workbench, ".workspace-research-dock {");
  assert.match(dock, /width: var\(--rail-width\)/, "研究坞常态宽度走令牌");
  assert.match(
    dock,
    /transition: width var\(--motion-duration-shape\)/,
    "宽度过渡必须走 shape 档，不再用 drawer 的挂载/卸载技巧",
  );
  assert.match(
    ruleBlock(workbench, ".workspace-research-dock--chat {"),
    /width: var\(--chat-panel-width\)/,
    "会话页签展开到 chatPanelWidth",
  );
  assert.match(ruleBlock(panel, ".chat-panel__messages {"), /scrollbar-gutter: stable/);
  assert.match(ruleBlock(panel, ".chat-session-library__scroll {"), /scrollbar-gutter: stable/);
  assert.doesNotMatch(ruleBlock(panel, ".chat-panel {"), /box-shadow/, "流内容器不带影");
  assert.match(ruleBlock(panel, ".chat-session-tab.is-active,"), /--ink-active/, "页签选中走行/卡族墨色叠加");
  assert.match(
    ruleBlock(panel, ".workspace-research-dock--chat .chat-panel {"),
    /width: var\(--chat-panel-width\)/,
    "展开期间聊天正文保持最终宽度，由 dock 裁剪而不是逐帧换行",
  );
  assert.match(ruleBlock(layout, ".chart-panel__stage {"), /overflow: hidden/, "冻结的 stage 必须裁剪溢出的 canvas");
  assert.match(
    ruleBlock(panel, ".chat-session-tab__label {"),
    /@apply type-control-md/,
    "会话页签与 dock 页签同为 28/13",
  );
  assert.match(ruleBlock(panel, ".chat-session-tab__label {"), /border-radius: inherit/, "焦点轮廓跟随页签形状");
  assert.match(
    ruleBlock(panel, ".chat-session-library__main.is-active,"),
    /--ink-active/,
    "会话库当前行走行/卡族选中态",
  );
  assert.match(
    ruleBlock(panel, ".chat-session-library__main {"),
    /transition: background-color var\(--motion-duration-hover\)/,
    "行 hover/选中必须带 120ms 背景过渡",
  );
  assert.match(ruleBlock(panel, ".chat-session-tab__close {"), /pointer-events: none/, "非活动关闭键不得留隐形热区");
  // 删除确认的布局契约：确认块必须落在被操作行**之外**（行下跨两列全宽），
  // 不能塞回与标题同一行的动作簇——那会把长标题压扁（本次修复的根因）。
  assert.match(
    ruleBlock(panel, ".chat-session-library__row {"),
    /grid-template-columns: minmax\(0, 1fr\) auto/,
    "会话行必须是两列 grid：标题可压缩、动作靠右",
  );
  assert.match(
    ruleBlock(panel, ".chat-session-library__confirm {"),
    /grid-column: 1 \/ -1/,
    "行内确认块必须跨两列全宽，插在被操作行之外",
  );
  assert.match(ruleBlock(chat, ".chat-reference-picker {"), /background: var\(--surface-row\)/, "内联选择器取井底");
  assert.doesNotMatch(ruleBlock(chat, ".chat-reference-picker {"), /pop-drop/, "内联选择器不借浮层 pop-drop");
  assert.match(
    ruleBlock(chat, ".chat-message__bubble {"),
    /background: transparent/,
    "助手正文是纸：消息流容器不得整体填灰",
  );
  assert.match(
    ruleBlock(chat, ".chat-message--user .chat-message__bubble {"),
    /background: var\(--surface-row\)/,
    "用户气泡取井底，不借选中态的墨色",
  );
  assert.match(ruleBlock(chat, ".chat-composer {"), /background: var\(--surface-row\)/, "输入区是一张井卡");
  assert.doesNotMatch(baseline, /@keyframes card-in/, "零消费者的 card-in 不该回流");
  assert.doesNotMatch(panel, /\.chat-drawer/, "旧的覆盖式抽屉类名不得回流");
});

test("centers the empty report state in the whole report panel", () => {
  // 空白报告页的空态按整块报告面板居中，而不是只在「画布建议」下方的剩余空间居中。
  const css = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");
  const panel = ruleBlock(
    css,
    ".workspace-research-dock__panel--report.workspace-research-dock__panel--report-empty {",
  );

  assert.match(panel, /display:\s*grid/, "空白报告面板必须是一格网格：建议轨与空态同格叠放");
  assert.match(panel, /grid-template-rows:\s*minmax\(0,\s*1fr\)/, "那一格必须吃满面板高度，空态才有整块面板可居中");
  assert.match(
    ruleBlock(
      css,
      ".workspace-research-dock__panel--report.workspace-research-dock__panel--report-empty > .report-projection-rail {",
    ),
    /align-self:\s*start/,
    "投影轨必须贴顶，不能跟着空态一起居中",
  );
  assert.match(
    ruleBlock(
      css,
      ".workspace-research-dock__panel--report.workspace-research-dock__panel--report-empty > .report-rail {",
    ),
    /align-self:\s*stretch/,
    "空态栏必须吃满整格，居中才是按整块面板算的",
  );
});

test("paints the offline canvas as a white card matching the research dock", () => {
  // 离线/无交易对时中栏不再是灰底上的一张浮卡：中栏自己就是白卡，状态条 + body 在卡内分层。
  const layout = readFileSync(new URL("../src/app/styles/workspace/workbench-layout.css", import.meta.url), "utf8");
  const css = readFileSync(new URL("../src/app/styles/workspace/workspace-empty.css", import.meta.url), "utf8");
  const empty = ruleBlock(css, ".workspace-canvas.workspace-canvas--empty {");

  assert.match(empty, /background: var\(--surface-content\)/, "离线中栏必须铺白");
  assert.match(empty, /border: 1px solid var\(--surface-border\)/, "白卡边与左右栏同规格");
  assert.match(empty, /border-radius: var\(--radius-panel\)/, "白卡圆角与左右栏同规格");
  assert.match(empty, /overflow: hidden/, "白卡必须裁剪内容，不能画进右栏");
  const canvas = ruleBlock(layout, ".workspace-canvas {");
  assert.match(canvas, /background: var\(--surface-content\)/, "画布与顶栏统一收口在单张白纸外框内");
  assert.match(canvas, /border: 1px solid var\(--surface-border\)/, "画布白卡边与左右栏同规格");
  assert.match(canvas, /border-radius: var\(--radius-panel\)/, "画布白卡圆角与左右栏同规格");
  assert.match(canvas, /gap: 0/, "顶栏与图表区无缝衔接，靠内部发丝线分层");

  // 有状态条时：状态条 auto、body 吃满剩余高度；状态条底部发丝线，body 垂直居中。
  assert.match(
    ruleBlock(css, ".workspace-canvas.workspace-canvas--empty.workspace-canvas--with-status {"),
    /grid-template-rows: auto minmax\(0, 1fr\)/,
    "状态条 + body 必须是 auto + 1fr 两行",
  );
  assert.match(
    ruleBlock(css, ".workspace-canvas__status-bar {"),
    /border-bottom: 1px solid var\(--surface-border\)/,
    "状态条必须有底部发丝线",
  );
  assert.match(ruleBlock(css, ".workspace-canvas__body {"), /place-content: center/, "body 空态居中");
  assert.match(ruleBlock(css, ".workspace-empty-body {"), /width: min\(100%, 480px\)/, "空态主体保留可读宽度");

  const panel = ruleBlock(css, "\n.workspace-offline-panel {");
  assert.match(panel, /border: 0/, "状态块不再是第二张浮卡");
  assert.match(panel, /background: transparent/, "状态块不再自带底色");
});

test("keeps the feedback width cap on the positioned stack, not on the pill", () => {
  // 「回补中」曾被折成两行（「回补／中」），看着像审美问题，其实是个自指约束：
  // 同一个 `max-width: min(420px, calc(100% - 24px))` 在 stack 与药丸上各写了一遍，
  // 而药丸是 stack 的**流内**子元素（见下面 `position: relative` 那条），于是它的 `100%`
  // 解析成"收缩包裹的父元素宽度"——药丸被卡到 `自身宽度 − 24px`，凭空少掉 24px。
  // 那点缺口本身不足以折行；把它变成"字内折行"的是 `__feedback-message` 上的
  // `overflow-wrap: anywhere`（最小内容宽度降到**一个字**）。两者叠加才是实机看到的样子。
  //
  // 契约：宽度上限只由 stack 一处承担。jsdom 没有布局引擎，折行无法被自动化验证，
  // 所以这里钉的是**源码形状**——这也是本仓对纯 CSS 缺陷唯一可用的护栏。
  const css = readFileSync(new URL("../src/app/styles/workspace/chart-foundation.css", import.meta.url), "utf8");
  const withoutComments = (block) => block.replace(/\/\*[\s\S]*?\*\//g, "");

  assert.match(
    withoutComments(ruleBlock(css, ".chart-panel__feedback-stack {")),
    /max-width: min\(420px, calc\(100% - 24px\)\)/,
    "宽度上限必须留在 stack 上——只有它的 100% 是图表面板宽度",
  );
  assert.doesNotMatch(
    withoutComments(ruleBlock(css, ".chart-panel__feedback {")),
    /max-width/,
    "药丸不得再写 max-width：它的 100% 是收缩包裹的父元素，会凭空吃掉 24px 并让文案在词中折行",
  );
  assert.match(
    withoutComments(ruleBlock(css, ".chart-panel__feedback-message {")),
    /overflow-wrap: anywhere/,
    "消息的 overflow-wrap 是有意选的（允许长文案断行）——改它要连这条契约一起改，别顺手",
  );
});

test("keeps the loading projection rail at the height of a loaded one", () => {
  // 加载占位与列表高度不同时，一次挂载会把报告栏顶两下。契约：加载态给一段保留高度。
  const css = readFileSync(new URL("../src/app/styles/workspace/report-signal-parts.css", import.meta.url), "utf8");

  assert.match(ruleBlock(css, ".report-projection-rail--loading {"), /min-height:/, "加载态必须与列表态占同一段高度");
});

test("emits the scrollbar end-gap tokens the sidebar consumes", () => {
  const tokens = readFileSync(new URL("../src/styles/tokens.css", import.meta.url), "utf8");
  const layout = readFileSync(new URL("../src/app/styles/layout/app-shell.css", import.meta.url), "utf8");

  for (const name of ["--scrollbar-top-gap", "--scrollbar-bottom-gap"]) {
    assert.match(tokens, new RegExp(`${name}:`), `${name} 必须由生成器发出`);
    assert.match(layout, new RegExp(`var\\(${name}\\)`), `${name} 的消费方不该消失`);
  }
});

test("lays the analysis periods out as a fixed three-column grid instead of relying on wrapping", () => {
  // 右栏可用宽度只有 296px，而 6 个周期按钮要 289px，dock 的细滚动条又吃掉 8–11px——靠
  // `flex-wrap` 的结果就是「1周」被挤到第二行（用户实机看见的那次回归）。所以形状必须**有意**：
  // 固定三列 = 两行×3，永不依赖换行。jsdom 没有布局引擎，这条源码契约是唯一能自动化的钉法。
  const css = readFileSync(new URL("../src/app/styles/workspace/analysis-controls.css", import.meta.url), "utf8");

  // **先钉"只许声明一次"**：同文件里出现第二处同名规则时，`ruleBlock` 读到的仍是第一处，
  // 于是下面三条断言会在"实际生效的是另一处"的情况下继续绿。本仓真发生过这种重复
  // （`.analysis-toolbar__group` 被写了两遍、后一处静默覆盖前一处），所以先把它堵死。
  const declarations = css.match(/\.analysis-toolbar__choices\s*\{/g) ?? [];
  assert.equal(declarations.length, 1, "周期排的选择器只许有一处声明（第二处会静默覆盖这一处）");

  const block = ruleBlock(css, ".analysis-toolbar__choices {");

  assert.match(block, /display: grid/, "周期排必须是网格，不是会换行的 flex 行");
  assert.match(
    block,
    /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/,
    "固定三列（两行×3）——这是有意形状，不是自适应",
  );
  assert.doesNotMatch(block, /flex-wrap/, "形状不许再依赖换行");
});

test("keeps the analysis group label at one effective declaration", () => {
  //  把这一档改成 13/600 主文字色，但同文件后面还留着一条同选择器规则（13/500 + `--text-2`），
  // 靠位置把它整段压住——实机量出来仍是灰 500，改的那条等于没改。`ruleBlock` 只读**第一处**，
  // 所以先钉"同文件只许一处声明"，再钉这一处的档位（连 `type-title-sm` 本身的定义一起）。
  const css = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");
  const typography = readFileSync(new URL("../src/app/styles/typography.css", import.meta.url), "utf8");

  const declarations = css.match(/\.analysis-toolbar__label\s*\{/g) ?? [];
  assert.equal(declarations.length, 1, "分组名只许一处声明（同文件第二处会静默覆盖这一处）");

  const block = ruleBlock(css, ".analysis-toolbar__label {");
  assert.match(block, /@apply type-title-sm/, "分组名走 `type-title-sm` 这一档");
  assert.match(block, /color: var\(--text\)/, "并且用的是主文字色，不是灰");

  const tier = ruleBlock(typography, "@utility type-title-sm {");
  assert.match(tier, /font-size: var\(--font-13\)/, "这一档字号 13");
  assert.match(tier, /font-weight: var\(--weight-semibold\)/, "字重 600");
});

test("defines the typography scale as Tailwind utilities so @apply can consume it", () => {
  const typography = readFileSync(new URL("../src/app/styles/typography.css", import.meta.url), "utf8");
  assert.doesNotMatch(
    typography,
    /@layer\s+utilities/,
    "自定义字阶必须走 @utility，不能放回不会被 @apply 识别的普通层",
  );
  for (const name of [
    "type-page-title",
    "type-title-lg",
    "type-title-sm",
    "type-title-md",
    "type-body-md",
    "type-body-xs",
    "type-body-2xs",
    "type-body-lg",
    "type-reading",
    "type-label-sm",
    "type-label-md",
    "type-data-xs",
    "type-data-md",
    "type-control-sm",
    "type-control-md",
    "type-control-lg",
  ]) {
    assert.match(typography, new RegExp(`@utility ${name} \\{`), `${name} 必须以 @utility 声明`);
  }
});

test("reports a custom selector without a component consumer", () => {
  assert.deepEqual(analyzeCss(".legacy-card { color: red; }", "export const Page = () => null;"), [".legacy-card"]);
});

test("accepts literal and conditional template class names", () => {
  const source = 'const className = `status-pill--${tone}`; const active = "is-active";';
  assert.deepEqual(analyzeCss(".status-pill--ok, .is-active { color: black; }", source), []);
});

test("does not let a non-class template bless a whole namespace", () => {
  // `chart-${…}-${…}` 是画布对象的 **id**（chart-object-state.ts 的 localChartObjectId），
  // 不是类名。旧规则把 `${` 前那一段当类名前缀，于是所有 `chart-*` 选择器都算“有引用”
  // ——孤儿选择器就此隐形（`.chart-panel__feedback-count` 就是这么被藏住的）。
  const source = "const id = crypto.randomUUID?.() ?? `chart-${Date.now()}-${seed}`;";
  assert.deepEqual(analyzeCss(".chart-panel__feedback-count { flex: none; }", source), [
    ".chart-panel__feedback-count",
  ]);
});

test("keeps a template-built variant and rejects its same-prefix neighbour", () => {
  // 插值只填**一段**类名：`chart-panel__feedback--${tone}` 授权 `--error` 这类变体，
  // 但不授权同前缀的 `-count`（那是另一个类名，必须自己出现在源码里）。
  const source = "const className = `chart-panel__feedback--${item.tone}`;";
  assert.deepEqual(
    analyzeCss(".chart-panel__feedback--error, .chart-panel__feedback-count { color: black; }", source),
    [".chart-panel__feedback-count"],
  );
});

test("keeps modal centering in Tailwind translate utilities instead of duplicating it in keyframes", () => {
  const modal = readFileSync(new URL("../src/ui/primitives/modal/Modal.tsx", import.meta.url), "utf8");
  const baseline = readFileSync(new URL("../src/app/styles/ui-baseline.css", import.meta.url), "utf8");
  assert.match(modal, /-translate-x-1\/2 -translate-y-1\/2/, "弹窗居中必须继续由 Tailwind translate 工具类承担");
  const keyframes = baseline.slice(baseline.indexOf("@keyframes modal-in"), baseline.indexOf("@keyframes page-up"));
  assert.doesNotMatch(
    keyframes,
    /-50%/,
    "弹窗 keyframes 不得再写 -50% 位移：Tailwind v4 的 translate 属性会与它叠加成双倍偏移",
  );
});

test("transitions press feedback through the scale property", () => {
  for (const path of ["../src/ui/primitives/button/Button.tsx", "../src/ui/primitives/icon-button/IconButton.tsx"]) {
    const source = readFileSync(new URL(path, import.meta.url), "utf8");
    assert.match(source, /scale_var\(--motion-duration-press\)_var\(--motion-easing-press\)/);
    assert.doesNotMatch(
      source,
      /transform_var\(--motion-duration-press\)_var\(--motion-easing-press\)/,
      "Tailwind v4 的 active:scale 写的是 scale 属性，过渡不能再挂在 transform 上",
    );
  }
});

test("aligns right-rail analysis actions to the content edge on one baseline", () => {
  const analysis = readFileSync(new URL("../src/app/styles/workspace/analysis-controls.css", import.meta.url), "utf8");
  const profile = readFileSync(new URL("../src/app/styles/workspace/profile-section.css", import.meta.url), "utf8");
  const report = readFileSync(new URL("../src/app/styles/workspace/research-report.css", import.meta.url), "utf8");

  assert.match(
    ruleBlock(analysis, ".analysis-workbench {"),
    /--analysis-action-edge-inset: calc\(var\(--space-12\) \+ 1px\);/,
    "动作光学补偿必须来自统一变量，不能在每处写死像素",
  );
  for (const [name, css, selector] of [
    ["分析周期", report, ".analysis-toolbar__section-head {"],
    ["本次分析", profile, ".analysis-run-section__header {"],
    ["参考历史报告", profile, ".analysis-support-row.analysis-run-section__reference {"],
  ]) {
    assert.match(ruleBlock(css, selector), /align-items: baseline/, `${name} 的标题与动作必须共用基线`);
  }
  for (const [css, selector] of [
    [report, ".analysis-toolbar__section-head > button:not(.button-solid) {"],
    [profile, ".analysis-run-section__header > button:not(.button-solid),"],
    [profile, ".analysis-run-section__group-row > button:not(.button-solid) {"],
    [report, ".analysis-support-row__actions {"],
  ]) {
    assert.match(
      ruleBlock(css, selector),
      /margin-right: calc\(var\(--analysis-action-edge-inset\) \* -1\);/,
      `${selector} 必须用统一负外边距把动作文字拉回内容右边界`,
    );
  }
});

test("stacks both indicator schemes so the rail reserves the taller height", () => {
  const profile = readFileSync(new URL("../src/app/styles/workspace/profile-section.css", import.meta.url), "utf8");
  assert.match(
    ruleBlock(profile, ".analysis-run-section__group-row {"),
    /align-items: center/,
    "指标方案行必须居中排布，使有/无「配置指标」时标签与动作位置一致",
  );
  assert.match(
    ruleBlock(profile, ".analysis-run-section__group-row {"),
    /min-height: var\(--control-height-dense\)/,
    "指标方案行必须按 dense 控件高度留位，避免「配置指标」出现/消失导致下方跳动",
  );
  assert.match(ruleBlock(profile, ".analysis-indicator-schemes {"), /display: grid/);
  const scheme = ruleBlock(profile, ".analysis-indicator-scheme {");
  assert.match(scheme, /grid-area: 1 \/ 1/, "两层必须叠在同一格内，由较高一层撑高容器");
  assert.match(scheme, /visibility: hidden/);
  assert.match(scheme, /pointer-events: none/);
  const active = ruleBlock(profile, ".analysis-indicator-scheme.is-active {");
  assert.match(active, /visibility: visible/);
  assert.match(active, /pointer-events: auto/);
});

test("ignores global selectors and typography utility rules", () => {
  assert.deepEqual(analyzeCss("body { margin: 0; } .type-title-md { font-size: 16px; }", "export {};"), []);
});

test("reports a custom selector declared in more than one stylesheet or twice in the same stylesheet", () => {
  assert.deepEqual(
    analyzeDuplicateSelectors([
      ["workspace.css", ".tool-card { color: var(--text); }"],
      ["settings.css", ".tool-card { color: var(--text); }"],
    ]),
    [".tool-card -> workspace.css, settings.css"],
  );
  assert.deepEqual(
    analyzeDuplicateSelectors([
      [
        "workspace.css",
        ".tool-card { color: var(--text); } .tool-card { color: var(--text-2); } @media (max-width: 640px) { .tool-card { padding: 0; } }",
      ],
    ]),
    [".tool-card -> workspace.css, workspace.css"],
  );
});

test("reports a raw structural color instead of a token", () => {
  assert.deepEqual(analyzeStructuralColors(".tool-card { color: #151a23; border-color: var(--line); }"), [
    "color: #151a23",
  ]);
});

test("passes when the raw structural color total stays within budget", () => {
  assert.deepEqual(
    analyzeStructuralColorBudget(
      [
        ["a.css", ".a { color: #151a23; }"],
        ["b.css", ".b { background: rgba(0, 0, 0, 0.5); }"],
      ],
      2,
    ),
    { total: 2, budget: 2, exceeded: false },
  );
});

test("fails when the raw structural color total exceeds budget", () => {
  assert.deepEqual(analyzeStructuralColorBudget([["a.css", ".a { color: #151a23; border-color: #fff; }"]], 1), {
    total: 2,
    budget: 1,
    exceeded: true,
  });
});

test("counts token-based declarations as zero raw structural colors", () => {
  assert.deepEqual(
    analyzeStructuralColorBudget([["a.css", ".a { color: var(--text); border-color: var(--line); }"]], 0),
    { total: 0, budget: 0, exceeded: false },
  );
});

test("reports a raw color literal in production source with its line number", () => {
  assert.deepEqual(
    analyzeSourceRawColors([
      ["a.ts", 'const a = 1;\nconst color = "#151a23";'],
      ["b.tsx", 'const style = { color: "rgba(0, 0, 0, 0.5)" };'],
    ]),
    ['a.ts:2: const color = "#151a23";', 'b.tsx:1: const style = { color: "rgba(0, 0, 0, 0.5)" };'],
  );
});

test("passes when the source raw color total stays within budget", () => {
  assert.deepEqual(analyzeSourceRawColorBudget([["a.ts", 'const color = "#151a23";']], 1), {
    total: 1,
    budget: 1,
    exceeded: false,
  });
});

test("fails when the source raw color total exceeds budget", () => {
  assert.deepEqual(analyzeSourceRawColorBudget([["a.ts", 'const color = "#151a23"; const border = "#dc2626";']], 1), {
    total: 2,
    budget: 1,
    exceeded: true,
  });
});

test("counts token references as zero raw colors in source", () => {
  assert.deepEqual(analyzeSourceRawColorBudget([["a.ts", "const color = rawDesignTokens.color.chart.up;"]], 0), {
    total: 0,
    budget: 0,
    exceeded: false,
  });
});
