import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";

import { TIMEFRAME_OPTIONS, timeframeOptionLabel, type MarketTimeframe } from "../constants";

interface TimeframeCatalogModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  chartTimeframe: MarketTimeframe;
  analysisTimeframe: MarketTimeframe;
  onChartTimeframeChange: (timeframe: MarketTimeframe) => void;
}

/**
 * 全部图表周期。低频周期不再行内展开（那会把头部撑成两行、直接压掉图表高度）。
 * 这里**平铺、不分组**：`TIMEFRAME_OPTIONS` 本身就是完整的时间顺序，平铺即可读；
 * 也不提供"把分析周期对齐过来"之类的动作——两个周期各自独立是有意的。
 */
export function TimeframeCatalogModal({
  open,
  onOpenChange,
  chartTimeframe,
  analysisTimeframe,
  onChartTimeframeChange,
}: TimeframeCatalogModalProps) {
  const t = useT();
  return (
    <Modal
      footer={
        // 收尾动作走全仓模态那一档（solid compact，与其他模态的「关闭」同形）：
        // ghost 纯文字会让弹窗里唯一的落点读起来像一句普通文案。
        <Button type="button" size="compact" onClick={() => onOpenChange(false)}>
          {t("完成", undefined, "modal.done")}
        </Button>
      }
      onOpenChange={onOpenChange}
      open={open}
      title={t("图表周期")}
    >
      <div className="timeframe-catalog">
        <div className="timeframe-catalog__options">
          {TIMEFRAME_OPTIONS.map((option) => (
            <Button
              aria-pressed={chartTimeframe === option.id}
              data-testid={`timeframe-option-${option.id}`}
              key={option.id}
              onClick={() => {
                onChartTimeframeChange(option.id);
                onOpenChange(false);
              }}
              size="dense"
              variant={chartTimeframe === option.id ? "solid" : "ghost"}
            >
              {timeframeOptionLabel(option.id)}
            </Button>
          ))}
        </div>
        {/* 报告只按分析周期生成，图表周期不参与分析——这一点界面上没有别处说明，所以留一句陈述。 */}
        <p className="timeframe-catalog__note">
          {t("报告按分析周期（当前 {timeframe}）生成，图表周期不参与分析。", {
            timeframe: timeframeOptionLabel(analysisTimeframe),
          })}
        </p>
      </div>
    </Modal>
  );
}
