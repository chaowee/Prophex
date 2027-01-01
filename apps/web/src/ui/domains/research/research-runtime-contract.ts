import type { ResearchSyncJobKind } from "@/generated/gateway-contracts";
import type { ResearchRunStatusResponse, ResearchSyncJob } from "@/generated/gateway-response-contracts";
import type { AnalogPresetId, OutputLanguage, ResearchLensId } from "@/generated/gateway-contracts";

export interface ResearchRunStartPayload {
  lens: ResearchLensId;
  symbol?: string | null;
  question?: string | null;
  analog_preset: AnalogPresetId;
  lookback_days: number;
  web_enabled: boolean;
  output_language: OutputLanguage;
}

export interface GlobalResearchRuntime {
  syncJob: ResearchSyncJob | null;
  syncActive: boolean;
  syncStartingKind: ResearchSyncJobKind | null;
  syncCancelling: boolean;
  syncPollError: boolean;
  runStatus: ResearchRunStatusResponse | null;
  startingRun: boolean;
  cancellingRun: boolean;
  runPollError: boolean;
  isBusy: boolean;
  cockpitVersion: number;
  documentsVersion: number;
  completedResearchId: string | null;
  consumeCompletedResearchId: (researchId: string) => void;
  startSyncJob: (payload: {
    kind: ResearchSyncJobKind;
    symbol?: string | null;
    force?: boolean;
  }) => Promise<ResearchSyncJob | null>;
  cancelSyncJob: () => Promise<void>;
  startRun: (payload: ResearchRunStartPayload) => Promise<void>;
  cancelRun: () => Promise<void>;
}
