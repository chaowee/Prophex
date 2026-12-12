/** 全局行情库入口、冷启动预热条与分层下载选项的英文词典。 */
export const EN_COPY_SETTINGS_MARKET_DATA: Record<string, string> = {
  下载范围: "Download scope",
  全部自选: "All watchlist",
  "仅 {symbol}": "{symbol} only",
  周期档位: "Timeframe tier",
  常用大周期: "Core higher timeframes",
  全部周期: "All timeframes",
  "1h / 4h / 1d / 1w，覆盖研究态势舱与主力分析，下载更快。":
    "1h / 4h / 1d / 1w — covers the Research Cockpit and primary analysis with faster warmup.",
  "含 15m / 30m 等全部 {count} 个周期，适合短线细周期复盘。":
    "All {count} timeframes including 15m and 30m for lower-timeframe review.",
  "将仅对 {symbol} × {timeframes} 个周期（共 {total} 段）下载所选深度。":
    "Downloads the chosen depth for {symbol} only × {timeframes} timeframes ({total} segments in total).",
  检查本地行情覆盖与下载历史: "Check local market coverage and download history",
  "同步中 {done}/{total}": "Syncing {done}/{total}",
  "正在下载 {symbol} {timeframe}，点击查看进度或取消":
    "Downloading {symbol} {timeframe}; click to view progress or cancel",
  "正在后台同步本地行情，点击查看进度": "Syncing local market data in the background; click to view progress",
  行情未预热: "Data not warmed",
  "自选标的尚未下载长周期历史，点击打开行情库":
    "Watchlist symbols lack long-range history; click to open the market data store",
  "{count} 个自选尚未预热长周期历史，点击管理本地行情库":
    "{count} watchlist symbols lack long-range history; click to manage local market data",
  本地行情预热建议: "Local market data warmup suggestion",
  本地行情未预热: "Local history not warmed",
  暂不提示: "Dismiss",
  "预热 1 年常用周期（1h/4h/1d/1w），解锁大结构与研究筹码。":
    "Warm up 1 year of core timeframes (1h/4h/1d/1w) for macro structure and Research volume profile.",
  快速预热: "Quick warmup",
  自定义: "Custom",
  "本地行情预热已完成。": "Local market data warmup finished.",
  "行情下载已结束，其中 {count} 段拉取失败，可在行情库查看详情。":
    "Market data download finished with {count} failed segments; open the market data store for details.",
  "本地行情下载失败，可在行情库查看失败段详情。":
    "Local market data download failed; open the market data store for segment details.",
  "已开始后台预热 1 年常用周期，可在左下角随时查看进度。":
    "Started 1-year core timeframe warmup in the background; track progress from the bottom-left bar.",
  "已接管后台运行中的行情下载任务。": "Attached to the market data download already running in the background.",
};
