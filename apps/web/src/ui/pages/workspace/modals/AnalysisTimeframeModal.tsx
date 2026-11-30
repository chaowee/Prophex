import { currentUiLanguage, useT } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeListLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";

import { defaultObjectiveTimeframe, defaultReferenceTimeframes } from "../analysis-reference-timeframes";
import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { TIMEFRAME_OPTIONS, timeframeOptionLabel } from "../constants";

interface AnalysisTimeframeModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  analysisTimeframe: AnalysisTimeframe;
  onAnalysisTimeframeChange: (timeframe: AnalysisTimeframe) => void;
  disabled?: boolean;
}

/**
 * 「更多」的唯一落点：**分析周期**（全部 11 档）。
 *
 * 参考周期与目标周期不是可选项，而是这个尺度的推论：它们在按钮下方以一行只读文字
 * 列出，让"这次会带哪些证据、TP2 读哪一档"可核对，但不提供控件。可改的第二证据集会让人给
 * 同一张图换陪审团，报告之间也就不再可比。
 *
 * 行内只放 6 个主档（那是有意的两行 × 3，见 `analysis-controls.css`），低频档只在这里出现。
 * 形状与图表头部那侧的 `TimeframeCatalogModal` 一致（同一张 `.timeframe-catalog` 布局、
 * 同一套选中语言 `Button size="dense"` + solid/ghost）。
 */
export function AnalysisTimeframeModal({
  open,
  onOpenChange,
  analysisTimeframe,
  onAnalysisTimeframeChange,
  disabled = false,
}: AnalysisTimeframeModalProps) {
  const t = useT();
  const referenceLabel = formatTimeframeListLabel(defaultReferenceTimeframes(analysisTimeframe), currentUiLanguage());
  const objective = defaultObjectiveTimeframe(analysisTimeframe);

  return (
    <Modal
      footer={
        <Button type="button" size="compact" onClick={() => onOpenChange(false)}>
          {t("完成", undefined, "modal.done")}
        </Button>
      }
      onOpenChange={onOpenChange}
      open={open}
      title={t("分析周期")}
    >
      <div className="timeframe-catalog">
        <section className="timeframe-catalog__group">
          <h3 className="timeframe-catalog__group-title">{t("主周期")}</h3>
          <div className="timeframe-catalog__options">
            {TIMEFRAME_OPTIONS.map((option) => (
              <Button
                aria-pressed={analysisTimeframe === option.id}
                data-testid={`analysis-timeframe-option-${option.id}`}
                disabled={disabled}
                key={option.id}
                onClick={() => onAnalysisTimeframeChange(option.id)}
                size="dense"
                variant={analysisTimeframe === option.id ? "solid" : "ghost"}
              >
                {timeframeOptionLabel(option.id)}
              </Button>
            ))}
          </div>
          <p className="timeframe-catalog__note">
            {t("{tp2} · 参考 {reference}（随分析尺度自动配）", {
              tp2: objective ? t("TP2 读 {timeframe}", { timeframe: timeframeOptionLabel(objective) }) : t("仅 TP1"),
              reference: referenceLabel,
            })}
          </p>
        </section>
      </div>
    </Modal>
  );
}
