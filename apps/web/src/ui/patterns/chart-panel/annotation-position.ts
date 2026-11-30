type AnnotationPositionInput = {
  anchor: { x: number; y: number };
  editor: { width: number; height: number };
  stage: { width: number; height: number };
  bottomReserved: number;
  /**
   * 左侧要避让的宽度。**默认 0**：工具轨是画布**外面**那一列，编辑器不会盖住它——默认值写的是
   * 工具轨的列宽（42），唯一调用方传 0，于是那条护栏守着一个不存在的配置。
   */
  leftReserved?: number;
  padding?: number;
};

export function resolveAnnotationPosition({
  anchor,
  editor,
  stage,
  bottomReserved,
  leftReserved = 0,
  padding = 8,
}: AnnotationPositionInput) {
  const minLeft = leftReserved + padding;
  const maxLeft = Math.max(minLeft, stage.width - editor.width - padding);
  const maxTop = Math.max(padding, stage.height - editor.height - bottomReserved - padding);
  let left = anchor.x + padding;
  let top = anchor.y + padding;

  if (left > maxLeft) left = anchor.x - editor.width - padding;
  if (top > maxTop) top = anchor.y - editor.height - padding;

  return {
    left: Math.round(Math.min(maxLeft, Math.max(minLeft, left))),
    top: Math.round(Math.min(maxTop, Math.max(padding, top))),
  };
}
