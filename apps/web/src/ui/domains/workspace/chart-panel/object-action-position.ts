interface OverlayRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface AssetActionPositionInput {
  anchor: { x: number; y: number } | null;
  toolbar: { width: number; height: number };
  bounds: { width: number; height: number };
  blocked?: OverlayRect[];
  padding?: number;
  insets?: { left?: number; top?: number };
}

function overlaps(a: OverlayRect, b: OverlayRect) {
  return a.left < b.left + b.width && a.left + a.width > b.left && a.top < b.top + b.height && a.top + a.height > b.top;
}

/**
 * Places the object toolbar around the object without changing chart layout.
 */
export function resolveAssetActionPosition({
  anchor,
  toolbar,
  bounds,
  blocked = [],
  padding = 12,
  insets,
}: AssetActionPositionInput) {
  const minLeft = Math.max(padding, insets?.left ?? padding);
  const minTop = Math.max(padding, insets?.top ?? padding);
  const clampLeft = (left: number) => Math.max(minLeft, Math.min(left, bounds.width - toolbar.width - padding));
  const clampTop = (top: number) => Math.max(minTop, Math.min(top, bounds.height - toolbar.height - padding));
  const right = bounds.width - toolbar.width - padding;
  const bottom = bounds.height - toolbar.height - padding;

  const aroundAnchor = anchor
    ? [
        { left: anchor.x + padding, top: anchor.y - toolbar.height - padding },
        { left: anchor.x - toolbar.width - padding, top: anchor.y - toolbar.height - padding },
        { left: anchor.x + padding, top: anchor.y + padding },
        { left: anchor.x - toolbar.width - padding, top: anchor.y + padding },
      ]
    : [];

  // 无锚点（锚点换算不出像素）时保持旧的首选：面板右上角。
  const corners = anchor
    ? [
        { left: right, top: bottom },
        { left: minLeft, top: bottom },
        { left: minLeft, top: minTop },
        { left: right, top: minTop },
      ]
    : [{ left: right, top: minTop }];

  const fitted = [...aroundAnchor, ...corners].map((candidate) => ({
    left: clampLeft(candidate.left),
    top: clampTop(candidate.top),
  }));
  const isFree = (candidate: { left: number; top: number }) =>
    !blocked.some((item) => overlaps({ ...candidate, width: toolbar.width, height: toolbar.height }, item));

  // 全被挡住时没有"对"的位置：退回首选（离交互点最近的那个），
  // 而不是"因为避让失败"就跳到另一个角落——那看起来像抖动。
  return fitted.find(isFree) ?? fitted[0]!;
}
