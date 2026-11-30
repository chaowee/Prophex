import type { MutableRefObject, ReactNode, RefObject } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { CapsuleTabs } from "@/ui/primitives/capsule-tabs/CapsuleTabs";

import { RESEARCH_TABS } from "./research-dock-constants";
import type { ResearchTab } from "./workspace-controller-types";

interface ResearchDockFrameProps {
  activeTab: ResearchTab;
  onTabChange: (tab: ResearchTab) => void;
  children: ReactNode;
  /** 聊天页签展开到 `--chat-panel-width`：有交易对的工作台为 true；无交易对的空壳固定 360。 */
  expandForChat?: boolean;
  dockRef?: RefObject<HTMLElement | null>;
  tabRefs?: MutableRefObject<Partial<Record<ResearchTab, HTMLButtonElement | null>>>;
  onWidthTransitionEnd?: () => void;
}

/** 研究坞的壳：页签 + 内容区。完整工作台与无交易对空壳共用，避免两套页签/宽度语义分家。 */
export function ResearchDockFrame({
  activeTab,
  onTabChange,
  children,
  expandForChat = true,
  dockRef,
  tabRefs,
  onWidthTransitionEnd,
}: ResearchDockFrameProps) {
  const t = useT();
  const chatExpanded = expandForChat && activeTab === "chat";
  return (
    <aside
      ref={dockRef}
      className={`workspace-research-dock${chatExpanded ? " workspace-research-dock--chat" : ""}`}
      aria-label={t("研究坞")}
      onTransitionEnd={(event) => {
        if (event.propertyName === "width" && event.target === event.currentTarget) onWidthTransitionEnd?.();
      }}
    >
      <CapsuleTabs
        ariaLabel={t("研究坞页签")}
        idPrefix="workspace-research"
        items={RESEARCH_TABS.map((tab) => ({
          ...tab,
          label: t(tab.label, undefined, tab.id === "chat" ? "dock.chat" : undefined),
        }))}
        onValueChange={onTabChange}
        stretch
        tabRefs={tabRefs}
        value={activeTab}
      />
      <div className={`workspace-research-dock__body${chatExpanded ? " workspace-research-dock__body--chat" : ""}`}>
        {children}
      </div>
    </aside>
  );
}

export function ResearchPanel({
  active,
  children,
  className,
  id,
}: {
  active: boolean;
  children: ReactNode;
  className?: string;
  id: ResearchTab;
}) {
  return (
    <div
      className={`workspace-research-dock__panel workspace-research-dock__panel--${id}${
        className ? ` ${className}` : ""
      }`}
      hidden={!active}
      id={`workspace-research-panel-${id}`}
      role="tabpanel"
      aria-labelledby={`workspace-research-tab-${id}`}
    >
      {children}
    </div>
  );
}
