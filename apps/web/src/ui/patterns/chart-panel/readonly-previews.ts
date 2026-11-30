import type { Chart } from "klinecharts";

import type { toOverlayPoints } from "./chart-panel-runtime";
import type { toReadonlyOverlayStyles, toSuggestionOverlayStyles } from "./drawing-style";

/**
 * 只读预览的渲染：一件辛苦挣来的事，两份读者（报告建议预览 / 客观位标记）。
 *
 * 这两类东西都不是用户画的、都不该被拖着走、都要在内容没变时不重画。把那段逻辑抄第二遍的
 * 代价不是重复几行，而是**下一轮只改一处**：预览忘了 `lock` 就能被拖动，忘了"仍在图上"
 * 的双检就会在图表重建后永远不再补画。
 *
 * 键由调用方给（`keyOf`）、前缀由这里拼：每套预览的真实键形状不同，不能写死在这里；
 * 而 id 也不能由调用方整条拼——清理是按前缀认人的，那条 id 与前缀一旦不一致，红法恰恰是
 * "画布上少了一整套预览"这种没人报警的样子。
 *
 * `points` 与 `styles` 的类型直接从那几个既有生产者身上取：渲染器不发明第三种形状，
 * 它接受的就是各处调用方本来产出的东西。
 */
type PreviewPoints = ReturnType<typeof toOverlayPoints>;
type PreviewStyles = ReturnType<typeof toSuggestionOverlayStyles> | ReturnType<typeof toReadonlyOverlayStyles>;

type ReadonlyPreviewBinding<T> = {
  /** 覆盖层 id 的命名空间（`suggestion:` / `plan-box:` / `level:`）：各套预览靠它互不清理。 */
  prefix: string;
  /** 前缀之后那半截键，由调用方定。 */
  keyOf: (item: T) => string;
  nameOf: (item: T) => string;
  pointsOf: (item: T) => PreviewPoints;
  stylesOf: (item: T) => PreviewStyles;
  noteOf: (item: T) => string;
  /** 内容签名：只有它变了才重画（预览 effect 每根实时 K 线都会跑一遍）。 */
  signatureOf: (item: T) => string;
  /**
   * 点选回调。**可选**：报告建议与方案框的预览不绑点击（画布上的建议菜单已退役）。
   * 不传就是一张安静的画。
   */
  onSelect?: (item: T) => void;
  /**
   * 跨 effect 运行保留的那张表：由调用方持有。**它不需要在图表重建时被清**——渲染前还会查
   * `chart.getOverlays({id})`，图层不在了就重画（见下面的 `exists` 双检）；签名表只是"内容没变就
   * 不重画"的省事手段。
   */
  signatures: Map<string, string>;
};

export function renderReadonlyPreviews<T>(chart: Chart, items: T[], binding: ReadonlyPreviewBinding<T>): void {
  // id 在这里拼，不由调用方给：清理按前缀认人，而"键里也得带上这个前缀"一旦漂移，
  // 表现是一套预览去清另一套的图层——不报错、只在画布上少东西。
  const idOf = (item: T) => `${binding.prefix}${binding.keyOf(item)}`;
  const nextIds = new Set(items.map(idOf));
  for (const overlay of chart.getOverlays()) {
    if (overlay.id.startsWith(binding.prefix) && !nextIds.has(overlay.id)) {
      chart.removeOverlay({ id: overlay.id });
    }
  }
  // 离开渲染集合的签名要一起丢掉：否则同一 id 的预览再出现时（例如"隐藏全部"切回来）
  // 签名仍然相等，会被当成"已渲染"而跳过，画布上却已经没有这个图层了。
  for (const id of binding.signatures.keys()) {
    if (!nextIds.has(id)) binding.signatures.delete(id);
  }
  for (const item of items) {
    const id = idOf(item);
    const signature = binding.signatureOf(item);
    // 除了签名相等，还要确认图层仍在图上：这张表由调用方自持，不校验就会在图表重建后
    // 永远停在"已签名"而不再补画。
    const exists = chart.getOverlays({ id }).length > 0;
    if (exists && binding.signatures.get(id) === signature) continue;

    const overlay = {
      id,
      name: binding.nameOf(item),
      points: binding.pointsOf(item),
      styles: binding.stylesOf(item),
      extendData: { note: binding.noteOf(item) },
      lock: true,
      onRightClick: (event: { preventDefault?: () => void }) => {
        event.preventDefault?.();
        return true;
      },
      ...(binding.onSelect ? { onClick: () => binding.onSelect?.(item) } : {}),
      zLevel: -1,
    };
    if (exists) chart.overrideOverlay(overlay);
    else chart.createOverlay(overlay);
    binding.signatures.set(id, signature);
  }
}
