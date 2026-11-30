import { rawDesignTokens } from "./raw";

const semanticTokens = {
  // 颜色**不在这里列一份**：`semanticTheme.colors` 是唯一那份（它用连字符命名，因为那才是
  // Tailwind 拿去拼工具类的那一层）。曾在这里再拼一遍驼峰名，等于给同一批值两个名字。
  radii: {
    card: rawDesignTokens.radius.card,
    // pill 必须桥进 Tailwind：`rounded-pill` 只被 Tailwind 认 `--radius-pill` 这个主题键，
    // 这里缺键时它一条 CSS 都不产出——Button 的胶囊会静默退成直角矩形。
    pill: rawDesignTokens.radius.pill,
    xl: rawDesignTokens.radius.xl,
  },
  shadows: {
    md: rawDesignTokens.shadow.md,
  },
  // 间距那一支**不在这里桥**：桥进 Tailwind 只会覆盖 12 个数字键，其余落回默认 rem 栈
  // ⇒ 同一刻度两个体系。CSS 侧走生成的 `--space-*`，TSX 侧走 Tailwind 数字键（N = 4N px）。
  // 字号那一支**不在这里桥**：`src/app/styles/typography.css` 的 `.type-*` 是字阶唯一的实现，
  // 再桥一套 `text-*` 工具类就等于给同一批字号第二个名字（行高还会分家）。要用字号就挂 `.type-*`。
  fontFamily: {
    // sans/mono 都桥过来：工具类若被使用必须落到内置字族，而不是 Tailwind 的默认栈
    //（ui-sans-serif / ui-monospace / SFMono…）——那会绕过 tokens.css 的同一份声明。
    sans: rawDesignTokens.font.family.sans.split(",").map((item) => item.trim()),
    mono: rawDesignTokens.font.family.mono.split(",").map((item) => item.trim()),
  },
} as const;

export const semanticTheme = {
  // 这一层是 Tailwind 拿去拼工具类的那一份：**每个键都只有一种写法**。
  // 键没有对应的类被用到时 Tailwind 一条 CSS 都不产出（产物里查不到），所以这里不留零读者的键——
  // 原有六个（panel-subtle / panel-muted / panel-active / border-strong / border-soft /
  // accent-primary-soft）经全树实测：源码里零次工具类使用、产物 CSS 里零条规则。
  colors: {
    "border-default": rawDesignTokens.color.border.default,
    "border-subtle": rawDesignTokens.color.border.subtle,
    "text-primary": rawDesignTokens.color.text.primary,
    "text-secondary": rawDesignTokens.color.text.secondary,
    "text-tertiary": rawDesignTokens.color.text.tertiary,
    "text-quaternary": rawDesignTokens.color.text.quaternary,
    "accent-primary": rawDesignTokens.color.accent.primary,
    white: rawDesignTokens.color.semantic.white,
  },
  radii: semanticTokens.radii,
  shadows: semanticTokens.shadows,
  fontFamily: semanticTokens.fontFamily,
} as const;
