import type { OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { AnalogPresetId, ResearchLensId, ResearchPulsePillar } from "@/generated/gateway-contracts";
import type { ResearchCockpitResponse, ResearchSyncJob } from "@/generated/gateway-response-contracts";

export interface ResearchPulseDetailProps {
  pillar: ResearchPulsePillar;
  cockpit: ResearchCockpitResponse;
  analogPreset: AnalogPresetId;
  onAnalogPresetChange: (preset: AnalogPresetId) => void;
  lookbackDays: 90 | 180 | 365;
  onLookbackDaysChange: (days: 90 | 180 | 365) => void;
  syncJob?: ResearchSyncJob | null;
  syncCancelling?: boolean;
  syncingMacro: boolean;
  fillingDaily: boolean;
  scanningBreadth: boolean;
  isRunning: boolean;
  onSyncMacro: (force?: boolean) => void;
  onFillDailyHistory: () => void;
  onScanBreadth: () => void;
  onCancelSyncJob?: () => void;
  onDeepDiveLens: (lens: ResearchLensId) => void;
  onClose: () => void;
  onAddAndInspectSymbol?: (sym: string) => void;
  onOpenMarketData?: (options?: OpenMarketDataOptions) => void;
}
