/**
 * 英文词典的唯一索引：按域拆文件（单文件 ≤500 行预算），在这里合成一张表。
 * 键 = 组件里的中文字面量（zh 定稿面），值 = 英文模板（`{name}` 占位符）。
 */
import { EN_COPY_CHAT } from "./chat";
import { EN_COPY_CHART } from "./chart";
import { EN_COPY_REPORT } from "./report";
import { EN_COPY_REPORT_OUTCOME } from "./report-outcome";
import { EN_COPY_REPORT_QUALITY } from "./report-quality";
import { EN_COPY_REPORT_STRUCTURE } from "./report-structure";
import { EN_COPY_RESEARCH } from "./research";
import { EN_COPY_SETTINGS } from "./settings";
import { EN_COPY_SETTINGS_ABOUT } from "./settings-about";
import { EN_COPY_SETTINGS_GUIDE } from "./settings-guide";
import { EN_COPY_SETTINGS_MARKET_DATA } from "./settings-market-data";
import { EN_COPY_SHELL } from "./shell";
import { EN_COPY_WORKSPACE } from "./workspace";

export const EN_COPY: Record<string, string> = {
  ...EN_COPY_SHELL,
  ...EN_COPY_SETTINGS,
  ...EN_COPY_SETTINGS_ABOUT,
  ...EN_COPY_SETTINGS_GUIDE,
  ...EN_COPY_SETTINGS_MARKET_DATA,
  ...EN_COPY_WORKSPACE,
  ...EN_COPY_CHAT,
  ...EN_COPY_CHART,
  ...EN_COPY_REPORT,
  ...EN_COPY_REPORT_QUALITY,
  ...EN_COPY_REPORT_OUTCOME,
  ...EN_COPY_REPORT_STRUCTURE,
  ...EN_COPY_RESEARCH,
};
