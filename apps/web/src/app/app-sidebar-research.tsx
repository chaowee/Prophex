import { ArrowUpRight, X } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { IconButton } from "@/ui/primitives/icon-button";
import {
  RESEARCH_LENS_SHORT_LABELS,
  STRATEGIC_BIAS_LABELS,
  strategicBiasTone,
} from "@/ui/pages/research/research-labels";
import type { ResearchDocumentSummaryItem, StrategicAnchorCard } from "@/generated/gateway-response-contracts";

export interface ResearchSidebarProps {
  documents: ResearchDocumentSummaryItem[];
  activeDocId: string | null;
  activeAnchor: StrategicAnchorCard | null;
  onNewResearch: () => void;
  onSelectDocument: (researchId: string) => void;
  onDeleteDocument?: (researchId: string) => void;
}

/** 唯一左栏的研究模式面：与工作台自选卡、设置菜单逐像素同源的行/卡族骨架。 */
export function ResearchSidebarSection({
  documents,
  activeDocId,
  activeAnchor,
  onNewResearch,
  onSelectDocument,
  onDeleteDocument,
}: ResearchSidebarProps) {
  const t = useT();
  const anchorTone = strategicBiasTone(activeAnchor?.strategic_bias);

  return (
    <>
      <div className="sidebar-research__nav" role="group" aria-label={t("研究导航")}>
        <button
          type="button"
          className={`sidebar-research__nav-item${activeDocId === null ? " is-active" : ""}`}
          aria-pressed={activeDocId === null}
          onClick={onNewResearch}
        >
          <strong>{t("研究态势舱")}</strong>
        </button>
      </div>

      {activeAnchor ? (
        <button
          type="button"
          className="sidebar-research__anchor"
          data-testid="sidebar-active-anchor"
          onClick={() => onSelectDocument(activeAnchor.research_id)}
        >
          <span className="sidebar-research__anchor-head">
            <span className="sidebar-research__anchor-label">
              <span className={`research-dot research-dot--${anchorTone}`} aria-hidden="true" />
              <span className="sidebar-research__label">{t("生效战略基线")}</span>
            </span>
            <ArrowUpRight size={13} className="sidebar-research__anchor-arrow" aria-hidden="true" />
          </span>
          <strong className="sidebar-research__anchor-title">{activeAnchor.title}</strong>
          <span className="sidebar-research__meta">
            {activeAnchor.symbol ?? t("全市场")} · {t(STRATEGIC_BIAS_LABELS[activeAnchor.strategic_bias])}
          </span>
        </button>
      ) : null}

      <div className="sidebar__section">
        <div className="sidebar-research__list" role="group" aria-label={t("历史研报列表")}>
          {documents.length > 0 ? (
            documents.map((item) => {
              const isSelected = activeDocId === item.research_id;
              const isTripped =
                item.guardrail_status === "price_invalidated" ||
                item.guardrail_status === "macro_invalidated" ||
                item.guardrail_status === "expired";
              const dotClass = item.anchor_active
                ? "sidebar-research__dot sidebar-research__dot--active"
                : isTripped
                  ? "sidebar-research__dot sidebar-research__dot--warn"
                  : null;
              return (
                <div
                  key={item.research_id}
                  className={`sidebar-research__row${isSelected ? " is-active" : ""}`}
                  data-testid={`sidebar-research-row-${item.research_id}`}
                >
                  <button
                    type="button"
                    className="sidebar-research__main"
                    aria-pressed={isSelected}
                    onClick={() => onSelectDocument(item.research_id)}
                  >
                    <span className="sidebar-research__title-line">
                      {dotClass ? <span className={dotClass} aria-hidden="true" /> : null}
                      <span className="sidebar-research__row-title">{item.title}</span>
                    </span>
                    <span className="sidebar-research__meta">
                      {item.symbol ?? t("全市场")} · {t(RESEARCH_LENS_SHORT_LABELS[item.lens])} ·{" "}
                      {formatTimestampOrDash(item.updated_at).slice(5, 16)}
                    </span>
                  </button>
                  {onDeleteDocument ? (
                    <IconButton
                      type="button"
                      className="sidebar-research__remove"
                      icon={<X size={12} strokeWidth={2} />}
                      label={t("删除研报 {title}", { title: item.title })}
                      size="chip"
                      variant="subtle"
                      onClick={(event) => {
                        event.stopPropagation();
                        onDeleteDocument(item.research_id);
                      }}
                    />
                  ) : null}
                </div>
              );
            })
          ) : (
            <div className="sidebar-empty">
              <strong>{t("暂无研究备忘录")}</strong>
              <span>{t("在右侧一键生成全维战略大盘研报。")}</span>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
