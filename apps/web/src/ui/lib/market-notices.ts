/**
 * 行情相关的**文案单一来源**：面板空态、工作台离线卡、分析离线卡与行情源状态机共用这一份，
 * 改一处所有出口同时变。
 *
 * 住在 `ui/lib` 而不是 `chart-panel/chart-utils`：读者横跨 pages / patterns / domains，
 * 而 lib 是最低层——放在 chart-panel 里会让 `ui/lib/market-source-state.ts` 反向依赖 patterns。
 */

/**
 * 「还在确认行情源」的文案：面板内空态与工作台的等待卡**共用同一份**，避免两处各抄一遍后走样。
 * 它只陈述"尚无结论"，既不承诺图表、也不断言故障。
 */
export const PENDING_MARKET_NOTICE = {
  title: "正在确认行情源",
} as const;

/**
 * 「行情不可用」系列的措辞**单一来源**：面板空态与工作台离线卡共用同一份，改一处两边同时变。
 * 不共用的话，同一个标题会在两处各写一遍，副文案还会一处写"Gateway"、一处写"网关"。
 */
export const MARKET_UNAVAILABLE_NOTICE = {
  title: "实时行情暂不可用",
  detail: "请检查网关与 Binance 连接后重试。",
} as const;

/** 「这次没取到 K 线」那句：市场层的失败消息与空态副文案共用，改一处两边同时变。 */
export const KLINE_FETCH_FAILED_DETAIL = "K 线这次没取到。这不代表该周期没有行情——重试或切换周期会再问一次。";

/**
 * 「问了但这一轮没拿到结论」：与上面那张等待卡**不是一回事**——那一张是"还没问"（本来就在等，
 * 给重试就是承诺一次没意义的重试），这一张是"问过了、没答上来"，所以它必须有出路。
 */
export const UNCONFIRMED_MARKET_NOTICE = {
  title: "没能确认行情源",
  detail: "连通诊断这一轮没拿到结论。行情可能可用，也可能不可用。",
} as const;
