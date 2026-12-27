import { useEffect, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import type { AnalogPresetId } from "@/generated/gateway-contracts";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

export function useResearchSelectionSync({
  selectedResearchId,
  marketDataVersion,
  activeDoc,
  openDocument,
  setActiveDoc,
  syncJobActiveRef,
  refreshCockpit,
}: {
  selectedResearchId: string | null;
  marketDataVersion: number;
  activeDoc: ResearchDocument | null;
  openDocument: (researchId: string) => Promise<void>;
  setActiveDoc: Dispatch<SetStateAction<ResearchDocument | null>>;
  syncJobActiveRef: MutableRefObject<boolean>;
  refreshCockpit: (opts?: { preset?: AnalogPresetId; days?: 90 | 180 | 365 }) => Promise<void>;
}) {
  // 初次挂载即响应非空 selectedResearchId，避免从其他页切回研究页时选中研报丢失。
  const prevSelectedIdRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (prevSelectedIdRef.current === selectedResearchId) return;
    prevSelectedIdRef.current = selectedResearchId;
    if (selectedResearchId === null) {
      setActiveDoc(null);
      return;
    }
    if (activeDoc?.research_id !== selectedResearchId) {
      void openDocument(selectedResearchId);
    }
  }, [activeDoc?.research_id, openDocument, selectedResearchId, setActiveDoc]);

  // 全局后台行情预热完成后静默刷新态势舱；同步任务运行期间跳过，任务结束时统一刷新一次。
  const prevMarketDataVersionRef = useRef(marketDataVersion);
  useEffect(() => {
    if (prevMarketDataVersionRef.current === marketDataVersion) return;
    prevMarketDataVersionRef.current = marketDataVersion;
    if (marketDataVersion > 0 && !syncJobActiveRef.current) {
      void refreshCockpit();
    }
  }, [marketDataVersion, refreshCockpit, syncJobActiveRef]);
}
