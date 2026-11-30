/**
 * 周期标签的唯一来源：中文给界面，英文给英文报告。
 *
 * 这张表只能在这里写一份：若在 `pages/workspace/constants.ts`（选项文案）与
 * `ui/lib/presentation.ts`（报告文案）各写一份，同一档周期就会在两个出口读成两个名字。
 * 英文一列就是 id 本身，由中文那张表的键集生成，不手抄。
 */
const TIMEFRAME_IDS = ["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"] as const;

const TIMEFRAME_LABELS_ZH: Record<string, string> = {
  "15m": "15分",
  "30m": "30分",
  "1h": "1小时",
  "2h": "2小时",
  "4h": "4小时",
  "6h": "6小时",
  "8h": "8小时",
  "12h": "12小时",
  "1d": "1天",
  "3d": "3天",
  "1w": "1周",
};

export const TIMEFRAME_LABELS = {
  "zh-CN": TIMEFRAME_LABELS_ZH,
  "en-US": Object.fromEntries(TIMEFRAME_IDS.map((id) => [id, id])),
};
