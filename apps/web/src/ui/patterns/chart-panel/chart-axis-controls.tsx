import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";

import type { ChartYAxisMode } from "./chart-layers-hidden";

export function ChartAxisControls({
  yAxisMode,
  onToggleLog,
  onResetAuto,
}: {
  yAxisMode: ChartYAxisMode;
  onToggleLog: () => void;
  onResetAuto: () => void;
}) {
  const t = useT();
  const isLog = yAxisMode === "log";
  return (
    <div className="chart-panel__axis-controls" role="group" aria-label={t("坐标轴控制")}>
      <Button
        aria-pressed={isLog}
        onClick={onToggleLog}
        size="dense"
        title={isLog ? t("对数坐标已开启，点击切回线性坐标") : t("切换对数价格坐标轴")}
        variant={isLog ? "solid" : "ghost"}
      >
        {t("对数")}
      </Button>
      <Button onClick={onResetAuto} size="dense" title={t("重置价格轴缩放，恢复随可视 K 线自动适配")} variant="ghost">
        {t("自动")}
      </Button>
    </div>
  );
}
