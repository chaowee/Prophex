/**
 * 把"用户输入的片段"解析成一个可交易的完整代码。
 *
 * 实机反馈：输入 `doge` 得到的是「未找到交易对 DOGE」——要求用户背出 `DOGEUSDT`
 * 并不合理。这里做两件事，规则都摆在明处：
 *   1. **精确命中**：输入本身就是目录里的代码（大小写不敏感）；
 *   2. **后缀补全**：输入 + 常见报价后缀命中目录里的代码（目录目前是 USDT 永续，
 *      所以后缀只有 USDT；`1000PEPE` 这类命名补不出来，那种情况交给候选列表）。
 * 补全出来的结果必须**如实告诉用户**（"已按 DOGEUSDT 添加"），不能悄悄改掉他输入的东西。
 */

/** 目录里的报价后缀。当前只有 USDT 永续，保留成列表以便将来扩。 */
const SYMBOL_QUOTE_SUFFIXES = ["USDT"] as const;

type SymbolQueryResolution =
  | { kind: "exact"; symbol: string }
  | { kind: "completed"; symbol: string; typed: string }
  | { kind: "none" };

export function resolveSymbolQuery(
  query: string,
  candidates: ReadonlyArray<{ symbol: string }>,
): SymbolQueryResolution {
  const typed = query.trim().toUpperCase();
  if (!typed) return { kind: "none" };
  const known = new Set(candidates.map((item) => item.symbol.toUpperCase()));
  if (known.has(typed)) return { kind: "exact", symbol: typed };
  for (const suffix of SYMBOL_QUOTE_SUFFIXES) {
    const completed = `${typed}${suffix}`;
    if (known.has(completed)) return { kind: "completed", symbol: completed, typed };
  }
  return { kind: "none" };
}
