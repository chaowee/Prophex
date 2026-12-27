export function isOverlaySurfaceTarget(target: EventTarget | null): boolean {
  return (
    target instanceof Element &&
    Boolean(
      target.closest(
        [
          ".chart-panel__object-toolbar",
          // 图层右键菜单：漏了它，点菜单里那几枚按钮的 pointerdown 会被算成"点了图"，
          // 菜单抢在 click 之前被收起——按钮看起来点了没反应。
          ".chart-panel__object-menu",
          ".chart-panel__annotation-input",
          ".chart-panel__discard-confirm",
          ".chart-panel__feedback",
          // 与 `chart-panel-overlays.tsx` 那两份名单同源。展开层是 `role="group"`，没有
          // `role=dialog` 兜住它——漏进来的表现是点它的空白处被算成"点了图"，
          // 于是浮层菜单被关掉、选中上下文被清掉。
          ".chart-panel__indicator-menu",
          // 浮层的共用记号：它们的类名各自诚实，但"是不是一块浮层"这件事
          // 只该有一个记号（与 `hasOpenChartPopover` 读的是同一个）。
          "[data-chart-popover]",
          "[role=dialog]",
        ].join(","),
      ),
    )
  );
}
