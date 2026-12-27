import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";

import { isDesktopHost } from "@/ui/lib/desktop-bridge";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import { Button } from "@/ui/primitives/button/Button";

import {
  GUIDE_NODE_ITEMS,
  GUIDE_SCENARIO_ITEMS,
  type GuideNavTarget,
  type GuideNodeId,
  type GuideScenarioId,
} from "./guide-content";
import type { DiagnosticsSummaryResponse, SettingsDataResponse } from "@/ui/domains/settings/settings-client";
import { SettingsGuideTopology, type GuideAxisStatus, type GuideLiveReadiness } from "./SettingsGuideTopology";

interface SettingsGuidePanelProps {
  settings: SettingsDataResponse;
  diagnostics: DiagnosticsSummaryResponse | null;
  onNavigateMode?: (mode: "workspace" | "research") => void;
  onSelectSection?: (section: SettingsSectionId) => void;
}

function resolveAxisStatus(
  diagnostics: DiagnosticsSummaryResponse | null,
  checkId: string,
  fallbackAttention?: boolean,
): GuideAxisStatus {
  const check = diagnostics?.checks.find((item) => item.check_id === checkId);
  if (check) {
    if (check.status === "ok") return "ok";
    if (check.status === "attention" || check.status === "fail") return "attention";
  }
  if (fallbackAttention) return "attention";
  return "unknown";
}

/** 设置页「使用说明」：双轨拓扑蓝图 + 5 组交易情境高亮 + 实时环境状态与直达入口（只读）。 */
export function SettingsGuidePanel({
  settings,
  diagnostics,
  onNavigateMode,
  onSelectSection,
}: SettingsGuidePanelProps) {
  const t = useT();
  const [scenarioId, setScenarioId] = useState<GuideScenarioId>("all");
  const [selectedNodeId, setSelectedNodeId] = useState<GuideNodeId>("cockpit");

  const readiness = useMemo<GuideLiveReadiness>(
    () => ({
      model: resolveAxisStatus(diagnostics, "deepseek_model", !settings.model.api_key_present),
      market: resolveAxisStatus(diagnostics, "market_live"),
      desktopShell: isDesktopHost(),
    }),
    [diagnostics, settings.model.api_key_present],
  );

  const activeNode = GUIDE_NODE_ITEMS.find((item) => item.id === selectedNodeId) ?? GUIDE_NODE_ITEMS[0];
  const nodeIndex = GUIDE_NODE_ITEMS.findIndex((item) => item.id === activeNode.id);
  const prevNode = nodeIndex > 0 ? GUIDE_NODE_ITEMS[nodeIndex - 1] : null;
  const nextNode = nodeIndex < GUIDE_NODE_ITEMS.length - 1 ? GUIDE_NODE_ITEMS[nodeIndex + 1] : null;

  const handleSelectScenario = (nextScenario: GuideScenarioId) => {
    setScenarioId(nextScenario);
    const def = GUIDE_SCENARIO_ITEMS.find((item) => item.id === nextScenario);
    const firstNode = def?.nodeOrder[0];
    if (def && def.id !== "all" && firstNode && !def.nodeOrder.includes(selectedNodeId)) {
      setSelectedNodeId(firstNode);
    }
  };

  const canExecuteAction = (action: GuideNavTarget): boolean =>
    action.kind === "mode" ? Boolean(onNavigateMode) : Boolean(onSelectSection);

  const runAction = (action: GuideNavTarget) => {
    if (action.kind === "mode") {
      onNavigateMode?.(action.mode);
    } else {
      onSelectSection?.(action.section);
    }
  };

  const visibleActions = activeNode.actions.filter(canExecuteAction);

  return (
    <div className="system-tools-page" data-testid="settings-guide-panel">
      <section className="system-panel">
        <div className="system-panel__head">
          <div>
            <h3>{t("工作链路")}</h3>
            <p className="guide-panel__lead">{t("按使用情境高亮对应路径；选中任一节点查看步骤、前提与边界。")}</p>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <SettingsGuideTopology
            scenarioId={scenarioId}
            selectedNodeId={activeNode.id}
            readiness={readiness}
            onSelectScenario={handleSelectScenario}
            onSelectNode={setSelectedNodeId}
            onOpenSection={onSelectSection}
          />
        </div>
      </section>

      <section className="system-panel" data-testid="guide-node-detail">
        <div className="system-panel__head">
          <div className="guide-detail__head-copy">
            <span className="guide-detail__rail-tag">
              {activeNode.rail === "strategic" ? t("战略上轨") : t("战术下轨")} · {activeNode.costTag}
            </span>
            <h3>{t(activeNode.title)}</h3>
          </div>
          <div className="guide-detail__pager">
            <Button
              size="dense"
              variant="quiet"
              disabled={!prevNode}
              onClick={() => prevNode && setSelectedNodeId(prevNode.id)}
            >
              {t("上一环节")}
            </Button>
            <Button
              size="dense"
              variant="quiet"
              disabled={!nextNode}
              onClick={() => nextNode && setSelectedNodeId(nextNode.id)}
            >
              {t("下一环节")}
            </Button>
          </div>
        </div>
        <div className="settings-action-list settings-action-list--tools">
          <div className="guide-detail__body">
            <p className="guide-detail__summary">{t(activeNode.summary)}</p>
            <ol className="guide-detail__steps">
              {activeNode.steps.map((step) => (
                <li key={step}>{t(step)}</li>
              ))}
            </ol>
            {activeNode.boundaries.length > 0 ? (
              <details className="guide-detail__faq settings-collapse">
                <summary className="guide-detail__faq-summary">
                  <span>{t("边界与说明（{count}）", { count: activeNode.boundaries.length })}</span>
                  <ChevronRight size={12} strokeWidth={2} aria-hidden="true" className="settings-collapse__chevron" />
                </summary>
                <dl className="guide-detail__faq-list">
                  {activeNode.boundaries.map((item) => (
                    <div key={item.q}>
                      <dt>{t(item.q)}</dt>
                      <dd>{t(item.a)}</dd>
                    </div>
                  ))}
                </dl>
              </details>
            ) : null}
            {visibleActions.length > 0 ? (
              <div className="guide-detail__actions">
                {visibleActions.map((action) => (
                  <Button key={action.label} size="dense" variant="quiet" onClick={() => runAction(action)}>
                    {t(action.label)}
                  </Button>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </section>
    </div>
  );
}
