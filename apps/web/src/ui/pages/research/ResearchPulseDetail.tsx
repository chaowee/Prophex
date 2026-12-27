import { useT } from "@/ui/lib/i18n/ui-language";

import { ResearchPulseAnalogsPanel } from "./ResearchPulseAnalogsPanel";
import { ResearchPulseBreadthPanel } from "./ResearchPulseBreadthPanel";
import { ResearchPulseMacroPanel } from "./ResearchPulseMacroPanel";
import { ResearchPulseStructurePanel } from "./ResearchPulseStructurePanel";
import type { ResearchPulseDetailProps } from "./research-pulse-detail-types";

export function ResearchPulseDetail(props: ResearchPulseDetailProps) {
  const t = useT();
  const { pillar } = props;

  return (
    <section className="research-detail" data-testid={`research-detail-${pillar}`} aria-label={t("脉搏详情展开板")}>
      {pillar === "macro" ? <ResearchPulseMacroPanel {...props} /> : null}
      {pillar === "structure" ? <ResearchPulseStructurePanel {...props} /> : null}
      {pillar === "analogs" ? <ResearchPulseAnalogsPanel {...props} /> : null}
      {pillar === "breadth" ? <ResearchPulseBreadthPanel {...props} /> : null}
    </section>
  );
}
