import type { ResearchDocumentSummaryItem, StrategicAnchorCard } from "@/generated/gateway-response-contracts";

export interface ResearchNotice {
  tone: "info" | "success" | "warning" | "error";
  text: string;
}

export interface ResearchSidebarSyncPayload {
  documents: ResearchDocumentSummaryItem[];
  activeDocId: string | null;
  activeAnchor: StrategicAnchorCard | null;
  onDeleteDocument?: (researchId: string) => void;
}
