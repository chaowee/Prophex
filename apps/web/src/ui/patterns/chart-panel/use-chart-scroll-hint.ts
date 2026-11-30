import { useEffect, useRef, useState } from "react";

/**
 * 「加载更早 K 线」按钮被撤掉之后，往左拖是取更早历史的唯一入口，不能变成"你得先知道"的暗门：
 * 每个图表上下文提示一次、6 秒后自己消失。
 *
 * 生命周期**由这里拥有**，不交给反馈层的 `dismissAfterMs`——那一套只为 primary 设计时，排在队列里的
 * 一次性消息会永远轮不到被清（"+N 条通知"永久多算一条），并会在它升为 primary 时复活。
 * 用 Set 记住已提示过的上下文：A→B→A 不重复，切到新上下文才再提示。
 */
export function useChartScrollHint(input: {
  /** 图表上下文（`symbol:timeframe`）：它变了才算"新的一屏"。 */
  contextKey: string;
  hasData: boolean;
  canLoadOlder: boolean;
}): boolean {
  const hintedRef = useRef(new Set<string>());
  const [showHint, setShowHint] = useState(false);
  const { canLoadOlder, contextKey, hasData } = input;
  useEffect(() => {
    if (hintedRef.current.has(contextKey)) return;
    // 数据到手、且这条路径真的能加载更早历史时才提示（否则是在承诺做不到的事）。
    if (!canLoadOlder || !hasData) return;
    hintedRef.current.add(contextKey);
    setShowHint(true);
  }, [canLoadOlder, contextKey, hasData]);
  useEffect(() => {
    // 计时器单独一个 effect、只依赖 `showHint`：若挂在上面那个里，每来一根新 K 线（依赖含数据根数）
    // 都会跑 cleanup 把它清掉且不再重挂（上下文已被记住），提示就永不消失。
    if (!showHint) return;
    const timer = window.setTimeout(() => setShowHint(false), 6_000);
    return () => window.clearTimeout(timer);
  }, [showHint]);
  return showHint;
}
