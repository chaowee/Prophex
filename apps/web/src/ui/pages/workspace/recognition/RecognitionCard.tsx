import { Check, MessageSquareShare, Plus } from "lucide-react";
import { memo } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import type { RecognitionItemResponse } from "@/ui/domains/workspace/recognition-client";

interface RecognitionCardProps {
  item: RecognitionItemResponse;
  isSelected: boolean;
  isOnCanvas: boolean;
  onSelect: (item: RecognitionItemResponse) => void;
  onHoverChange: (itemId: string | null) => void;
  onAdopt: (item: RecognitionItemResponse) => void;
  onAskAssistant?: (item: RecognitionItemResponse) => void;
}

export const RecognitionCard = memo(function RecognitionCard({
  item,
  isSelected,
  isOnCanvas,
  onSelect,
  onHoverChange,
  onAdopt,
  onAskAssistant,
}: RecognitionCardProps) {
  const t = useT();
  const dirLabel = item.direction === "bullish" ? t("偏多") : item.direction === "bearish" ? t("偏空") : t("收敛");

  return (
    <li
      className={`recognition-card${isSelected ? " is-selected" : ""}`}
      onMouseEnter={() => onHoverChange(item.item_id)}
      onMouseLeave={() => onHoverChange(null)}
    >
      <button type="button" className="recognition-card__main" aria-pressed={isSelected} onClick={() => onSelect(item)}>
        <div className="recognition-card__head">
          <div className="recognition-card__title-row">
            <span
              className={`recognition-card__dot recognition-card__dot--${item.direction}`}
              title={dirLabel}
              aria-label={dirLabel}
            />
            <strong className="recognition-card__title">{item.title}</strong>
          </div>
          <div className="recognition-card__status-row">
            <span className="recognition-card__freshness">{item.freshness_label}</span>
            {item.intrabar_status === "breached" ? (
              <span className="recognition-card__breached" title={item.intrabar_note ?? undefined}>
                {t("盘中已击穿")}
              </span>
            ) : null}
          </div>
        </div>
        <p className="recognition-card__evidence">{item.evidence}</p>
        {item.intrabar_status === "breached" && item.intrabar_note ? (
          <p className="recognition-card__confluence">{item.intrabar_note}</p>
        ) : null}
        {item.confluence_note ? <p className="recognition-card__confluence">{item.confluence_note}</p> : null}
      </button>
      <div className="recognition-card__actions">
        <Button
          size="dense"
          variant="quiet"
          leadingIcon={isOnCanvas ? <Check size={12} /> : <Plus size={12} />}
          onClick={() => onAdopt(item)}
        >
          {isOnCanvas ? t("已在画布") : t("上图")}
        </Button>
        {onAskAssistant ? (
          <Button
            size="dense"
            variant="quiet"
            leadingIcon={<MessageSquareShare size={12} />}
            onClick={() => onAskAssistant(item)}
          >
            {t("问助手")}
          </Button>
        ) : null}
      </div>
    </li>
  );
});
