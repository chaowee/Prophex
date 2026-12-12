import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";

import {
  GUIDE_NODE_ITEMS,
  GUIDE_SCENARIO_ITEMS,
  type GuideHealthAxis,
  type GuideNodeDef,
  type GuideNodeId,
  type GuideScenarioId,
} from "./guide-content";

export type GuideAxisStatus = "ok" | "attention" | "unknown";

export interface GuideLiveReadiness {
  model: GuideAxisStatus;
  market: GuideAxisStatus;
  desktopShell: boolean;
}

interface SettingsGuideTopologyProps {
  scenarioId: GuideScenarioId;
  selectedNodeId: GuideNodeId;
  readiness: GuideLiveReadiness;
  onSelectScenario: (scenarioId: GuideScenarioId) => void;
  onSelectNode: (nodeId: GuideNodeId) => void;
  onOpenSection?: (section: "models" | "diagnostics") => void;
}

function nodeStatus(axis: GuideHealthAxis, readiness: GuideLiveReadiness): GuideAxisStatus | null {
  if (axis === "model") return readiness.model;
  if (axis === "market") return readiness.market;
  return null;
}

function dotClass(status: GuideAxisStatus): string {
  if (status === "ok") return "guide-node__dot guide-node__dot--ok";
  if (status === "attention") return "guide-node__dot guide-node__dot--warn";
  return "guide-node__dot guide-node__dot--muted";
}

const GUIDE_AXIS_STATE_LABELS: Record<"model" | "market", Record<GuideAxisStatus, string>> = {
  model: {
    ok: "模型已就绪",
    attention: "模型未就绪",
    unknown: "模型状态确认中",
  },
  market: {
    ok: "行情已连通",
    attention: "行情未就绪",
    unknown: "行情状态确认中",
  },
};

function axisStatusLabel(axis: "model" | "market", status: GuideAxisStatus): string {
  return GUIDE_AXIS_STATE_LABELS[axis][status];
}

function GuideNodeTile({
  node,
  isSelected,
  isDimmed,
  stepNumber,
  readiness,
  onSelect,
}: {
  node: GuideNodeDef;
  isSelected: boolean;
  isDimmed: boolean;
  stepNumber: number | null;
  readiness: GuideLiveReadiness;
  onSelect: (id: GuideNodeId) => void;
}) {
  const t = useT();
  const status = nodeStatus(node.healthAxis, readiness);
  const classNames = ["guide-node"];
  if (isSelected) classNames.push("is-selected");
  if (isDimmed) classNames.push("is-dimmed");

  return (
    <button
      type="button"
      className={classNames.join(" ")}
      data-testid={`guide-node-${node.id}`}
      aria-pressed={isSelected}
      onClick={() => onSelect(node.id)}
    >
      <span className="guide-node__head">
        <span className="guide-node__marker">
          {stepNumber !== null ? (
            <span className="guide-node__step">{String(stepNumber).padStart(2, "0")}</span>
          ) : (
            <span
              className={
                node.id === "strategic_anchor" ? "guide-node__glyph guide-node__glyph--diamond" : "guide-node__glyph"
              }
              aria-hidden="true"
            />
          )}
          <span className="guide-node__cost">{node.costTag}</span>
        </span>
        {status !== null ? (
          <span
            className={dotClass(status)}
            title={t(axisStatusLabel(node.healthAxis as "model" | "market", status))}
            aria-label={t(axisStatusLabel(node.healthAxis as "model" | "market", status))}
          />
        ) : null}
      </span>
      <strong className="guide-node__title">{t(node.title)}</strong>
      <span className="guide-node__sub">{t(node.subtitle)}</span>
    </button>
  );
}

/** 双轨拓扑蓝图：战略上轨 × 战术下轨，支持 5 组交易情境高亮与实时诊断状态点叠加。 */
export function SettingsGuideTopology({
  scenarioId,
  selectedNodeId,
  readiness,
  onSelectScenario,
  onSelectNode,
  onOpenSection,
}: SettingsGuideTopologyProps) {
  const t = useT();
  const scenario = GUIDE_SCENARIO_ITEMS.find((item) => item.id === scenarioId) ?? GUIDE_SCENARIO_ITEMS[0];
  const isAll = scenario.id === "all";
  const scenarioNodeSet = new Set(scenario.nodeOrder);
  const activeEdgeSet = new Set(scenario.activeEdges);

  const strategicNodes = GUIDE_NODE_ITEMS.filter((item) => item.rail === "strategic");
  const tacticalNodes = GUIDE_NODE_ITEMS.filter((item) => item.rail === "tactical");

  const stepOf = (id: GuideNodeId): number | null => {
    if (isAll) return null;
    const idx = scenario.nodeOrder.indexOf(id);
    return idx >= 0 ? idx + 1 : null;
  };

  const edgeHighlighted = (edgeId: string): boolean => {
    if (!isAll) return activeEdgeSet.has(edgeId);
    const [from, to] = edgeId.split("-");
    return from === selectedNodeId || to === selectedNodeId;
  };

  const bridgeActive = edgeHighlighted("strategic_anchor-analysis");

  return (
    <div className="guide-topology" data-testid="guide-topology">
      <div className="guide-topology__controls">
        <div className="guide-topology__scenarios" role="group" aria-label={t("使用情境")}>
          {GUIDE_SCENARIO_ITEMS.map((item) => (
            <Button
              key={item.id}
              size="dense"
              variant={item.id === scenario.id ? "solid" : "quiet"}
              aria-pressed={item.id === scenario.id}
              onClick={() => onSelectScenario(item.id)}
            >
              {t(item.label)}
            </Button>
          ))}
        </div>
        <p className="guide-topology__scenario-summary" data-testid="guide-scenario-summary">
          {t(scenario.summary)}
        </p>
      </div>

      <div className="guide-topology__blueprint">
        <div className="guide-rail">
          <div className="guide-rail__label">
            <span>{t("战略上轨")}</span>
            <em>{t("2–8 周 · 宏观与体制")}</em>
          </div>
          <div className="guide-rail__grid">
            {strategicNodes.map((node, index) => {
              const nextNode = strategicNodes[index + 1];
              return (
                <div key={node.id} className="guide-rail__slot">
                  <GuideNodeTile
                    node={node}
                    isSelected={selectedNodeId === node.id}
                    isDimmed={!isAll && !scenarioNodeSet.has(node.id)}
                    stepNumber={stepOf(node.id)}
                    readiness={readiness}
                    onSelect={onSelectNode}
                  />
                  {nextNode ? (
                    <span
                      className={`guide-conduit${edgeHighlighted(`${node.id}-${nextNode.id}`) ? " is-active" : ""}`}
                      aria-hidden="true"
                    />
                  ) : null}
                </div>
              );
            })}
            <div className="guide-rail__slot guide-rail__slot--meta" aria-hidden="true">
              <div className="guide-rail__horizon-note">
                <span>{t("低频定调")}</span>
                <em>{t("划定边界 · 守失效条件")}</em>
              </div>
            </div>
          </div>
        </div>

        <div className={`guide-bridge${bridgeActive ? " is-active" : ""}`} aria-hidden="true">
          <svg className="guide-bridge__svg" viewBox="0 0 800 40" preserveAspectRatio="none">
            <path d="M 500 0 L 500 20 L 300 20 L 300 36" className="guide-bridge__path" fill="none" />
            <polygon points="295,32 305,32 300,39" className="guide-bridge__arrow" />
          </svg>
          <span className="guide-bridge__tag">{t("角色隔离单向注入")}</span>
        </div>

        <div className="guide-rail">
          <div className="guide-rail__label">
            <span>{t("战术下轨")}</span>
            <em>{t("单标的 · 15m–1w")}</em>
          </div>
          <div className="guide-rail__grid">
            {tacticalNodes.map((node, index) => {
              const nextNode = tacticalNodes[index + 1];
              return (
                <div key={node.id} className="guide-rail__slot">
                  <GuideNodeTile
                    node={node}
                    isSelected={selectedNodeId === node.id}
                    isDimmed={!isAll && !scenarioNodeSet.has(node.id)}
                    stepNumber={stepOf(node.id)}
                    readiness={readiness}
                    onSelect={onSelectNode}
                  />
                  {nextNode ? (
                    <span
                      className={`guide-conduit${edgeHighlighted(`${node.id}-${nextNode.id}`) ? " is-active" : ""}`}
                      aria-hidden="true"
                    />
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="guide-readiness" data-testid="guide-readiness-strip">
        <div className="guide-readiness__items">
          <span className="guide-readiness__item">
            <span className={dotClass(readiness.model)} aria-hidden="true" />
            <span>{t(axisStatusLabel("model", readiness.model))}</span>
          </span>
          <span className="guide-readiness__item">
            <span className={dotClass(readiness.market)} aria-hidden="true" />
            <span>{t(axisStatusLabel("market", readiness.market))}</span>
          </span>
          <span className="guide-readiness__item">
            <span
              className={
                readiness.desktopShell
                  ? "guide-node__dot guide-node__dot--ok"
                  : "guide-node__dot guide-node__dot--muted"
              }
              aria-hidden="true"
            />
            <span>{readiness.desktopShell ? t("桌面托盘可用") : t("浏览器运行中")}</span>
          </span>
        </div>
        {onOpenSection && (readiness.model === "attention" || readiness.market === "attention") ? (
          <div className="guide-readiness__actions">
            {readiness.model === "attention" ? (
              <Button size="dense" variant="quiet" onClick={() => onOpenSection("models")}>
                {t("配置模型")}
              </Button>
            ) : null}
            {readiness.market === "attention" ? (
              <Button size="dense" variant="quiet" onClick={() => onOpenSection("diagnostics")}>
                {t("查看诊断")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
