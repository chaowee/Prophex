import { readFile, writeFile } from "node:fs/promises";

const root = new URL("../", import.meta.url);
const tokenPath = new URL("src/ui/tokens/design-tokens.json", root);
const cssPath = new URL("src/styles/tokens.css", root);
const tokens = JSON.parse(await readFile(tokenPath, "utf8"));

// JSON 分两层：`minimal`（基础色阶与语义角色，唯一颜色真值）→ 应用别名层（`var(--基础名)`）
// 与布局/字阶/动效令牌。只产出在仓库内有真实消费者的 CSS 变量。
const { minimal } = tokens;
const { bg, surface, text, border, accent, semantic } = tokens.color;
const { shadow, radius, space, font, layout, controlHeight, scrollbar, breakpoint, motion } = tokens;

const ramp = (name, scale) =>
  Object.entries(scale)
    .map(([step, value]) => `  --${name}-${step}: ${value};`)
    .join("\n");

const specLayer = `:root {
${ramp("brand", minimal.primitive.brand)}
${ramp("background", minimal.primitive.background)}
  --success: ${minimal.semantic.success};
  --success-subtle: ${minimal.semantic.successSubtle};
  --success-border: ${minimal.semantic.successBorder};
  --success-text: ${minimal.semantic.successText};
  --destructive: ${minimal.semantic.destructive};
  --destructive-subtle: ${minimal.semantic.destructiveSubtle};
  --destructive-border: ${minimal.semantic.destructiveBorder};
  --destructive-text: ${minimal.semantic.destructiveText};
  --warning-subtle: ${minimal.semantic.warningSubtle};
  --warning-border: ${minimal.semantic.warningBorder};
  --warning-text: ${minimal.semantic.warningText};
  --color-surface: ${minimal.semantic.surface};
  --color-popover: ${minimal.semantic.popover};
  --color-text: ${minimal.semantic.foreground};
  --color-text-muted: ${minimal.semantic.textMuted};
  --color-primary: ${minimal.semantic.primary};
  --color-border: ${minimal.semantic.border};
  --color-border-strong: ${minimal.semantic.borderStrong};
  --sidebar: ${minimal.semantic.sidebar};
  --spacing: ${minimal.semantic.spacing};
  --radius: ${minimal.semantic.radius};
  --radius-sm: ${minimal.semantic.radiusSm};
  --shadow: ${minimal.semantic.shadowBase};
  --shadow-md: ${minimal.semantic.shadowMd};
  --shadow-lg: ${minimal.semantic.shadowLg};`;

const appLayer = `  --bg-app: ${bg.app};
  --bg-input: ${bg.input};
  --surface-subtle: ${surface.subtle};
  --surface-backdrop: ${surface.backdrop};
  --text: ${text.primary};
  --text-2: ${text.secondary};
  --text-3: ${text.tertiary};
  --text-4: ${text.quaternary};
  --line: ${border.default};
  --surface-border: ${border.subtle};
  --surface-border-strong: ${border.strong};
  --surface-border-faint: ${border.faint};
  --border-subtle: ${border.subtle};
  --border-hover: ${border.strong};
  --border-accent: ${border.accent};
  --accent-brand: ${accent.primary};
  --accent-brand-soft: ${accent.primarySoft};
  --accent-brand-border: ${border.accent};
  --warn: ${semantic.warning};
  --warn-soft: ${semantic.warnSoft};
  --white: ${semantic.white};
  --light-page: ${bg.page};
  --light-line: ${border.default};
  --light-text: ${text.primary};
  --light-text-2: ${text.secondary};
  --light-text-3: ${text.tertiary};
  --shadow-focus-ring: inset 0 0 0 2px ${accent.primarySoft};
  --ink-hover: ${surface.inkHover};
  --ink-active: ${surface.inkActive};
  --shadow-selected: ${shadow.selected};
${Object.entries(radius)
  .filter(([step]) => step !== "xl")
  .map(([step, value]) => `  --radius-${step}: ${value};`)
  .join("\n")}
${Object.entries(space)
  .map(([step, value]) => `  --space-${step}: ${value};`)
  .join("\n")}
  --sidebar-width: ${layout.sidebarWidth};
  --rail-width: ${layout.railWidth};
  --chat-panel-width: ${layout.chatPanelWidth};
  --chat-content-width: ${layout.chatContentWidth};
  --chat-session-tab-min-width: ${layout.chatSessionTabMinWidth};
  --chat-session-tab-max-width: ${layout.chatSessionTabMaxWidth};
  --chat-reference-picker-max-height: ${layout.chatReferencePickerMaxHeight};
  --header-height: ${layout.headerHeight};
  --market-quote-width: ${layout.marketQuoteWidth};
  --workspace-gap: ${layout.workspaceGap};
  --rem-base: ${layout.remBase};
  --breakpoint-desktop: ${breakpoint.desktop};
${Object.entries(controlHeight)
  .map(([step, value]) => `  --control-height-${step}: ${value};`)
  .join("\n")}
  --font-sans: ${font.family.sans};
  --font-mono: ${font.family.mono};
${Object.entries(font.size)
  .map(([step, value]) => `  --font-${step}: ${value};`)
  .join("\n")}
${Object.entries(font.weight)
  .map(([step, value]) => `  --weight-${step}: ${value};`)
  .join("\n")}
${Object.entries(font.lineHeight)
  .map(([step, value]) => `  --leading-${step}: ${value};`)
  .join("\n")}
${Object.entries(motion.duration)
  .map(([step, value]) => `  --motion-duration-${step}: ${value};`)
  .join("\n")}
${Object.entries(motion.easing)
  .map(([step, value]) => `  --motion-easing-${step}: ${value};`)
  .join("\n")}
  --scrollbar-size: ${scrollbar.size};
  --scrollbar-thumb: ${scrollbar.thumb};
  --scrollbar-thumb-hover: ${scrollbar.thumbHover};
  --scrollbar-border: ${scrollbar.border};
  --scrollbar-track: ${scrollbar.track};
  --scrollbar-top-gap: ${scrollbar.topGap};
  --scrollbar-bottom-gap: ${scrollbar.bottomGap};
  --surface-app: ${bg.shell};
  --surface-page: ${bg.page};
  --surface-content: ${surface.panel};
  --surface-panel: ${surface.panel};
  --surface-row: ${surface.muted};
  --surface-control: ${semantic.white};
  --content-surface-border: ${border.subtle};
  --page-shell-content-width: ${layout.pageShellContentWidth};
  --btn-solid-bg: ${bg.strong};
  --btn-solid-hover: ${semantic.btnSolidHover};
  --btn-solid-disabled: ${semantic.btnSolidDisabled};
  --btn-danger-text: ${semantic.btnDangerText};
  --btn-danger-bg: ${semantic.btnDangerBg};
  --bg-overlay-subtle: ${surface.subtle};
  --chart-up: ${tokens.color.chart.up};
  --chart-down: ${tokens.color.chart.down};
}`;

// 其余画布细项色（均线组、网格等）不进 CSS，由 TS 直读 JSON 交给 klinecharts；
// 涨跌两色同步输出为 `--chart-up` / `--chart-down`，供研究图台原生 SVG 与微比例条与画布保持同源。
const content = `/* Generated from src/ui/tokens/design-tokens.json. Do not edit directly. */\n${specLayer}\n${appLayer}\n`;

if (process.argv.includes("--check")) {
  const current = await readFile(cssPath, "utf8");
  if (current !== content) throw new Error("tokens.css is out of date; run pnpm tokens:generate");
} else {
  await writeFile(cssPath, content, "utf8");
}
