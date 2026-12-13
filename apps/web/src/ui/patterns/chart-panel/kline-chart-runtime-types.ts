import type { Chart, KLineData } from "klinecharts";
import type { MutableRefObject, RefObject } from "react";

import type { OlderBarsLoader } from "./chart-engine-bridge";
import type { ChartYAxisMode } from "./chart-layers-hidden";
import type { ChartIndicatorInstance } from "./chart-types";

export type RuntimeOptions = {
  dataPricePrecision: number;
  dataVolumePrecision?: number;
  /** 窗口右端之外还有更新的 K 线（用户正在浏览历史）？klinecharts 右边缘的回补门据此开关。 */
  hasNewerBars?: boolean;
  /** 深度左滑超出窗口预算后裁掉了右端 K 线：当前引擎最右一根仍是历史切片而非实时当下。 */
  hasTrimmedRightEdge?: boolean;
  /** 用户持久化的蜡烛宽度（`2..50`）。 */
  barSpace?: number;
  onBarSpaceChange?: (barSpace: number) => void;
  /** 主图 Y 轴线性 / 对数模式。 */
  yAxisMode?: ChartYAxisMode;
  onIndicatorPaneHeightChange?: (indicatorId: string, height: number) => void;
  instances: ChartIndicatorInstance[];
  isActive: boolean;
  klineData: KLineData[];
  language: string;
  /** 回到最新：右边缘（backward）请求时重载最新窗口（React 侧整窗换掉，见 getBars）。 */
  loadNewerBars?: (onSettled?: () => void) => void;
  /** 往左取一段更早的历史：滚到左边缘时由 klinecharts 的 forward 加载触发。 */
  loadOlderBars?: OlderBarsLoader;
  /**
   * 视口是不是停在最右（最新的那一根在屏内）。**这是"跟随 / 浏览"唯一的判据**：
   * 不能由"上一次加载走了哪条路"推导——到库首空手而归、请求失败、重放被挡这几种情况下
   * 用户明明在看历史却仍会被判"实时"，一次重连就把视口整窗换到当下。
   */
  onViewportFollowingChange?: (atLatest: boolean) => void;
  /**
   * 用户**显式**要求回到最新（工具条那枚入口）：每次递增一次。它与"滚到右缘"是同义的两条路，
   * 都靠 `returnToLatestRef` 落在"停在当下"上——差别只是谁来置位（引擎自己那次在 `getBars` 的
   * `backward` 分支，这一支由这里置）。**不能用"窗口变新了"去猜**：数据在浏览态落地也可能是前插
   * 或补拉，把它当回程会平白把人按到最右边。
   */
  returnToLatestToken?: number;
  /** 从设置页下载历史返回工作台时递增，解锁引擎 forward 历史加载门而不搬动当前视口。 */
  historyUnlockToken?: number;
  /** 右侧留白占绘图区宽度的百分比；只决定落位，持久化归调用方。 */
  rightMarginPercent?: number;
  /** 拖动/缩放停稳后回报当前留白百分比；调用方负责写回本地视口状态。 */
  onRightMarginChange?: (percent: number) => void;
  symbol: string;
  timeframe: string;
  timezone: string;
};

export type KlineChartRuntime = {
  barListenersRef: MutableRefObject<Set<(bar: KLineData) => void>>;
  chartRef: MutableRefObject<Chart | null>;
  chartVersion: number;
  containerRef: RefObject<HTMLDivElement | null>;
  indicatorError: string | null;
  overlaySignaturesRef: MutableRefObject<Map<string, string>>;
};
