import { useState } from "react";

export function useSymbolSelectionController() {
  // 空串 = 还没有选中任何一个交易对。这里替用户预选 BTCUSDT 会让"打开工作站"变成一次
  // 系统自己做的决定（自选列表还没读到就能确定要画哪个符号的图）。
  const [selectedSymbolId, setSelectedSymbolId] = useState("");
  const [searchQuery, setSearchQuery] = useState("");

  return {
    selectedSymbolId,
    setSelectedSymbolId,
    searchQuery,
    setSearchQuery,
  };
}
