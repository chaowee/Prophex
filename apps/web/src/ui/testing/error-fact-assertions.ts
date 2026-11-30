/**
 * 测试里的**错误事实断言**：槽位存事实、渲染时组装，断言只看组装出的句子。
 *
 * 一份而不是每个测试各写一个 `*Text()`：断言口径若按文件分叉，"这条断言为什么过"就会
 * 随文件漂移。`null`/`undefined` 归空串（"没有错误"），其余交给 `formatErrorFact`。
 */
import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";

export function factText(value: MessageFact | null | undefined): string {
  return value === null || value === undefined ? "" : formatErrorFact(value);
}
