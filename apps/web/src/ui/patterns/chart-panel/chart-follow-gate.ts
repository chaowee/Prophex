/**
 * 「该不该把视口带回最新」——只认**平移回程**这一个手势。
 *
 * 这条判据是纯几何的：运行时同时订阅 `onScroll` 与 `onVisibleRangeChange`，只要
 * `getVisibleRange.to >= getDataList.length`（视口右端贴到/越过数据末端）就当成"用户回程了"，
 * 触发一次整窗重载 + `scrollToRealTime`。**滚轮缩放正好会走 `onVisibleRangeChange`**，于是
 * "放大看一眼"被误读成"回到最新"——半秒后（那次取数的往返）图跳到最新的那一屏。
 *
 * 只认平移：**区间宽度不变**是"平移"与"缩放"在数据上的分界——缩放一定要改变宽度，
 * 所以它结构上不可能满足下面三条。即便某个版本的引擎把缩放也派发给 `onScroll`，这里仍然不会误判。
 *
 * 三个输入都是指数（引擎自己列表里的下标，`getVisibleRange` 与 `getDataList.length` 同一套坐标）：
 * - `browsing`：用户是不是正在看历史（运行时那边就是 `hasNewerBars`，等于"视口不在最右"）。
 * - `previous` / `next`：这次事件**前后**的可视区间。
 * - `barCount`：引擎当前列表长度。
 *
 * **为什么不用引擎自己的右边缘门**（`_dataLoadMore.backward`）：那道门只在 init 与 backward 两次
 * 回调里被写，浏览中的前插走增量路径、不会再 init，于是从"跟随"翻到"浏览"时要靠**整表重建**才能
 * 打开——正是首次左拖最不该付的代价（引擎重建 + 指标全量重算）。我们本来就有"还有更新的数据"这个
 * 事实，门只在真用到时判一次。
 */

interface VisibleRangeSnapshot {
  from: number;
  to: number;
}

interface FollowGateInput {
  /** 正在浏览历史（不在跟随态）。跟随中不需要"回程"——本来就在右缘。 */
  browsing: boolean;
  previous: VisibleRangeSnapshot;
  next: VisibleRangeSnapshot;
  barCount: number;
}

export function shouldReturnToLatest({ browsing, previous, next, barCount }: FollowGateInput): boolean {
  if (!browsing) return false;
  // 宽度变了 = 缩放（或任何改变可视跨度的操作），不是平移回程。
  if (next.to - next.from !== previous.to - previous.from) return false;
  // 必须**从数据区外回到/越过末端**：`to` 已被引擎钳到它自己列表的长度，所以贴住右缘时
  // `to === barCount`。要求上一次还没贴边，既表达"回程"这个方向，也顺带消掉"已经贴在边缘
  // 不动也重复触发"（那种情况下 `previous.to` 已经 >= barCount）。
  if (previous.to >= barCount) return false;
  return next.to >= barCount;
}

/**
 * 视口是不是停在最右（最新的那一根在屏内）——**跟随 / 浏览两态唯一的判据**。
 *
 * 与上面的回程门用同一套坐标（引擎自己列表里的下标），但这里问的是"此刻在哪"，不带方向：
 * 往回拖一格即为假；在中间放大时同样为假（最新的那根离开了屏幕）；`to` 被引擎钳到列表长度，
 * 所以贴住右缘时 `to === barCount`（多取一格的余量不会把它推到 barCount 之上）。
 */
export function viewportIsAtLatest(visibleRange: VisibleRangeSnapshot, barCount: number): boolean {
  return visibleRange.to >= barCount;
}
