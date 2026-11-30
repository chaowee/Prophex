import { useState } from "react";
import { ChartNoAxesCombined, FileText, MessageSquare, ScanSearch } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";

import { ResearchDockFrame, ResearchPanel } from "./research-dock-frame";
import { ResearchEmptyState } from "./research-empty-state";
import { DEFAULT_RESEARCH_TAB, type ResearchTab } from "./workspace-controller-types";

/** 无交易对时的研究坞：页签完整保留，每个页签只陈述自己的空态；不拉任何按交易对的数据。 */
export function WorkspaceResearchDockEmpty() {
  const t = useT();
  const [activeTab, setActiveTab] = useState<ResearchTab>(DEFAULT_RESEARCH_TAB);
  const hint = t("从左侧选择交易对");
  return (
    <ResearchDockFrame activeTab={activeTab} onTabChange={setActiveTab} expandForChat={false}>
      <ResearchPanel
        active={activeTab === "recognition"}
        className="workspace-research-dock__panel--empty"
        id="recognition"
      >
        <ResearchEmptyState
          icon={<ScanSearch size={20} strokeWidth={1.8} />}
          title={t("先选择交易对")}
          detail={t("选择交易对后可扫描当前周期的趋势、支阻与经典形态。")}
          hint={hint}
        />
      </ResearchPanel>
      <ResearchPanel active={activeTab === "analysis"} className="workspace-research-dock__panel--empty" id="analysis">
        <ResearchEmptyState
          icon={<ChartNoAxesCombined size={20} strokeWidth={1.8} />}
          title={t("先选择交易对")}
          detail={t("选择交易对后可启动分析。")}
          hint={hint}
        />
      </ResearchPanel>
      <ResearchPanel active={activeTab === "report"} className="workspace-research-dock__panel--empty" id="report">
        <ResearchEmptyState
          icon={<FileText size={20} strokeWidth={1.8} />}
          title={t("先选择交易对")}
          detail={t("报告按交易对归档。")}
          hint={hint}
        />
      </ResearchPanel>
      <ResearchPanel active={activeTab === "chat"} className="workspace-research-dock__panel--empty" id="chat">
        <ResearchEmptyState
          icon={<MessageSquare size={20} strokeWidth={1.8} />}
          title={t("先选择交易对")}
          detail={t("选择交易对后可打开工作台会话。")}
          hint={hint}
        />
      </ResearchPanel>
    </ResearchDockFrame>
  );
}
