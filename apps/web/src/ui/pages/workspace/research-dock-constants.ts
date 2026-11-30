import type { CapsuleTabItem } from "@/ui/primitives/capsule-tabs/CapsuleTabs";

import type { ResearchTab } from "./workspace-controller-types";

// 右栏四段，顺序是 识别 / 分析 / 报告 / 会话。
export const RESEARCH_TABS: readonly CapsuleTabItem<ResearchTab>[] = [
  { id: "recognition", label: "识别" },
  { id: "analysis", label: "分析" },
  { id: "report", label: "报告" },
  { id: "chat", label: "会话" },
];
