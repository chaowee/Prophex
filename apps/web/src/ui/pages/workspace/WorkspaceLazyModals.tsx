import { lazy, Suspense, useState, type ComponentProps } from "react";

import type { HistoryReferenceModal } from "./modals/HistoryReferenceModal";
import type { TechnicalInputsModal } from "./modals/TechnicalInputsModal";
import type { TimeframeCatalogModal } from "./modals/TimeframeCatalogModal";

const LazyHistoryReferenceModal = lazy(async () => {
  const mod = await import("./modals/HistoryReferenceModal");
  return { default: mod.HistoryReferenceModal };
});
const LazyTechnicalInputsModal = lazy(async () => {
  const mod = await import("./modals/TechnicalInputsModal");
  return { default: mod.TechnicalInputsModal };
});
const LazyTimeframeCatalogModal = lazy(async () => {
  const mod = await import("./modals/TimeframeCatalogModal");
  return { default: mod.TimeframeCatalogModal };
});

interface WorkspaceLazyModalsProps {
  technicalProps: ComponentProps<typeof TechnicalInputsModal>;
  timeframeProps: ComponentProps<typeof TimeframeCatalogModal>;
  historyProps: ComponentProps<typeof HistoryReferenceModal>;
}

export function WorkspaceLazyModals({ technicalProps, timeframeProps, historyProps }: WorkspaceLazyModalsProps) {
  const [everTechnical, setEverTechnical] = useState(false);
  const [everTimeframe, setEverTimeframe] = useState(false);
  const [everHistory, setEverHistory] = useState(false);

  if (technicalProps.open && !everTechnical) setEverTechnical(true);
  if (timeframeProps.open && !everTimeframe) setEverTimeframe(true);
  if (historyProps.open && !everHistory) setEverHistory(true);

  if (!everTechnical && !everTimeframe && !everHistory) return null;

  return (
    <Suspense fallback={null}>
      {everTechnical ? <LazyTechnicalInputsModal {...technicalProps} /> : null}
      {everTimeframe ? <LazyTimeframeCatalogModal {...timeframeProps} /> : null}
      {everHistory ? <LazyHistoryReferenceModal {...historyProps} /> : null}
    </Suspense>
  );
}
