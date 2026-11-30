/** 每页签的会话滚动位置：语义锚点优先，像素位置兜底。 */

export interface ChatScrollPosition {
  /** `seq:<n>` 或 `streaming`；空串表示没有可用锚点。 */
  anchorKey: string;
  /** 锚点顶部相对滚动容器的位置（通常是负数或 0）。 */
  anchorTop: number;
  scrollTop: number;
}

function anchorKeyOf(element: HTMLElement): string {
  const seq = element.dataset.seq;
  if (seq !== undefined) return `seq:${seq}`;
  if (element.dataset.streaming !== undefined) return "streaming";
  return "";
}

/** 取当前视口里第一条可见消息作为锚点；没有消息时保留 scrollTop。 */
export function captureChatScroll(container: HTMLElement): ChatScrollPosition {
  const elements = Array.from(container.querySelectorAll<HTMLElement>("[data-seq], [data-streaming]"));
  const containerTop = container.getBoundingClientRect().top;
  for (const element of elements) {
    const rect = element.getBoundingClientRect();
    if (rect.bottom - containerTop <= 0) continue;
    return {
      anchorKey: anchorKeyOf(element),
      anchorTop: rect.top - containerTop,
      scrollTop: container.scrollTop,
    };
  }
  return { anchorKey: "", anchorTop: 0, scrollTop: container.scrollTop };
}

/** 按锚点恢复；锚点已不在（消息被删/压缩）时退回 scrollTop。 */
export function restoreChatScroll(container: HTMLElement, position: ChatScrollPosition): boolean {
  const target = position.anchorKey.startsWith("seq:")
    ? container.querySelector<HTMLElement>(`[data-seq="${position.anchorKey.slice(4)}"]`)
    : position.anchorKey === "streaming"
      ? container.querySelector<HTMLElement>("[data-streaming]")
      : null;
  if (target === null) {
    container.scrollTop = position.scrollTop;
    return false;
  }
  const containerTop = container.getBoundingClientRect().top;
  const targetTop = target.getBoundingClientRect().top - containerTop;
  container.scrollTop += targetTop - position.anchorTop;
  return true;
}
