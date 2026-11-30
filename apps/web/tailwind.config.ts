import type { Config } from "tailwindcss";
import { semanticTheme } from "./src/ui/tokens/semantic";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: semanticTheme.colors,
      borderRadius: semanticTheme.radii,
      boxShadow: semanticTheme.shadows,
      // `spacing` **刻意不桥**：桥了只覆盖 12 个键，其余键落回 Tailwind 默认的 rem 栈，
      // 于是同一刻度上「2 = 2px」与「3 = 9.75px」并存——数字大的反而小。数字键一律走 Tailwind
      // 默认语义（N = 4N px = `--space-{4N}`），CSS 侧要用令牌就写 `var(--space-*)`。
      fontFamily: semanticTheme.fontFamily,
    },
  },
  plugins: [],
} satisfies Config;
