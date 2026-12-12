/** 跨页面共享的全局行情库入口类型：位于 ui/lib/ 下层，供 app 外壳与各业务页单向引用。 */

export type MarketDownloadScope = "all" | "focus";

export interface OpenMarketDataOptions {
  focusSymbol?: string | null;
  scope?: MarketDownloadScope;
}
