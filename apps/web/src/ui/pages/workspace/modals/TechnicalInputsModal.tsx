import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { currentUiLanguage, useT } from "@/ui/lib/i18n/ui-language";
import { Modal } from "@/ui/primitives/modal/Modal";
import { Button } from "@/ui/primitives/button";
import { CapsuleTabs, type CapsuleTabItem } from "@/ui/primitives/capsule-tabs/CapsuleTabs";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { parseMotionDuration, prefersReducedMotion } from "@/ui/lib/motion";
import { IndicatorCheckTable } from "../IndicatorCheckTable";
import { ObjectiveFactsPanel } from "../ObjectiveFactsPanel";
import { useLaneFacts } from "../use-lane-facts";
import { useIndicatorCheck } from "../use-indicator-check";
import {
  groupTechnicalInputs,
  TECHNICAL_INPUT_AUDIENCE_LABELS,
  TECHNICAL_INPUT_ITEMS,
  technicalInputGroupAudience,
  timeframeOptionLabel,
} from "../constants";
import { type AnalysisTimeframe, type IndicatorMode, type IndicatorPresetId } from "@/generated/gateway-contracts";
import {
  DEFAULT_ANALYSIS_CUSTOM_INDICATORS,
  formatAnalysisPresetLabel,
  resolveEffectiveAnalysisIndicators,
} from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import {
  formatIndicatorSpecLabel,
  type IndicatorSpecPayload,
} from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";

type TechnicalInputTab = "inventory" | "facts" | "check";

const TABS: readonly CapsuleTabItem<TechnicalInputTab>[] = [
  { id: "inventory", label: "注入清单" },
  { id: "facts", label: "客观背景" },
  { id: "check", label: "数据核对" },
];

interface TechnicalInputsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedSymbolId: string;
  analysisTimeframe: AnalysisTimeframe;
  referenceTimeframes: readonly AnalysisTimeframe[];
  /** TP2 的来源周期；`null` = 已是最高档。 */
  objectiveTimeframe: AnalysisTimeframe | null;
  indicatorMode?: IndicatorMode;
  indicatorPreset?: IndicatorPresetId;
  customIndicators?: readonly IndicatorSpecPayload[];
}

const INPUT_GROUPS = groupTechnicalInputs();

/**
 * 「技术输入」：本次分析会收到的技术数据、当前客观背景与核对结果。
 *
 * 三页签分开三种问题：
 * - 注入清单：只列注入了哪些块，不放对照状态与说明；
 * - 客观背景：分析主周期 + 参考周期的当前读数（只读，不是候选）；
 * - 数据核对：指标逐根对照表。
 *
 * 默认只开注入清单；背景和核对只在各自页签取数，关闭弹窗不请求。
 * 弹窗高度随内容，超过 `max-height` 由当前 panel 滚动。
 */
export function TechnicalInputsModal({
  open,
  onOpenChange,
  selectedSymbolId,
  analysisTimeframe,
  referenceTimeframes,
  objectiveTimeframe,
  indicatorMode = "preset",
  indicatorPreset = "balanced",
  customIndicators = DEFAULT_ANALYSIS_CUSTOM_INDICATORS,
}: TechnicalInputsModalProps) {
  const [activeTab, setActiveTab] = useState<TechnicalInputTab>("inventory");
  const t = useT();
  const activeSpecs = useMemo(
    () => resolveEffectiveAnalysisIndicators(indicatorMode, indicatorPreset, customIndicators),
    [customIndicators, indicatorMode, indicatorPreset],
  );
  const presetLabel = t(formatAnalysisPresetLabel(indicatorPreset));
  const checkTarget = `${selectedSymbolId} · ${formatTimeframeLabel(analysisTimeframe, currentUiLanguage())}`;
  const check = useIndicatorCheck(
    selectedSymbolId,
    analysisTimeframe,
    open && activeTab === "check",
    indicatorMode,
    activeSpecs,
    indicatorPreset,
  );

  const backgroundTimeframes = useMemo(() => {
    const seen = new Set<string>();
    const items: { timeframe: string; role: "main" | "reference" | "objective" }[] = [];
    for (const timeframe of [
      analysisTimeframe,
      ...(objectiveTimeframe ? [objectiveTimeframe] : []),
      ...referenceTimeframes,
    ]) {
      if (seen.has(timeframe)) continue;
      seen.add(timeframe);
      items.push({
        timeframe,
        role: timeframe === analysisTimeframe ? "main" : timeframe === objectiveTimeframe ? "objective" : "reference",
      });
    }
    return items;
  }, [analysisTimeframe, objectiveTimeframe, referenceTimeframes]);
  const factTimeframes = useMemo(() => backgroundTimeframes.map((item) => item.timeframe), [backgroundTimeframes]);
  const facts = useLaneFacts({
    symbol: selectedSymbolId,
    timeframes: factTimeframes,
    enabled: open && activeTab === "facts",
  });

  // 页签切换的高度过渡：加载中先停在切换前的高度，数据落地后再量内容并过渡，
  // 避免先塌成一句「正在读取」再把弹窗撑开。高度属于 shape 档（420ms），布局变化走 WAAPI
  // （design-system §6）；页签内容只做 140ms opacity——与换标的/切会话同一档，不做位移。
  // jsdom 里没有布局，整段跳过。
  const contentRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const lastTabRef = useRef<TechnicalInputTab>(activeTab);
  const reservedHeightRef = useRef<number | null>(null);
  const heightAnimationRef = useRef<Animation | null>(null);
  const panelAnimationRef = useRef<Animation | null>(null);
  const panelReady =
    activeTab === "inventory" ||
    (activeTab === "facts" &&
      !facts.loading &&
      (facts.lanes.size > 0 || facts.unavailable.length > 0 || !!facts.error)) ||
    (activeTab === "check" && !check.isLoading && (check.data !== null || check.error !== null));

  useLayoutEffect(() => {
    const content = contentRef.current;
    if (!open || !content) {
      lastTabRef.current = activeTab;
      reservedHeightRef.current = null;
      return;
    }
    const panel = panelRef.current;
    if (!panel || !content.offsetHeight) return;

    const switched = lastTabRef.current !== activeTab;
    if (switched) {
      lastTabRef.current = activeTab;
      reservedHeightRef.current = content.getBoundingClientRect().height;
      if (!prefersReducedMotion() && typeof panel.animate === "function") {
        panelAnimationRef.current?.cancel();
        const panelStyle = getComputedStyle(panel);
        const duration = parseMotionDuration(panelStyle.getPropertyValue("--motion-duration-veilIn")) || 140;
        const easing = panelStyle.getPropertyValue("--motion-easing-veilIn").trim() || "ease-out";
        panelAnimationRef.current = panel.animate([{ opacity: 0 }, { opacity: 1 }], { duration, easing });
      }
    }

    const body = content.querySelector<HTMLElement>(".technical-inputs-modal__body");
    if (!body) return;
    const maxHeight = Number.parseFloat(getComputedStyle(content).maxHeight);
    if (!Number.isFinite(maxHeight)) return;
    const bodyStyle = getComputedStyle(body);
    const bodyPadding = Number.parseFloat(bodyStyle.paddingTop) + Number.parseFloat(bodyStyle.paddingBottom);
    if (!Number.isFinite(bodyPadding)) return;
    const chrome = content.offsetHeight - body.offsetHeight;

    const commitHeight = (next: number, animate: boolean) => {
      const from = content.getBoundingClientRect().height;
      const target = Math.ceil(next);
      heightAnimationRef.current?.cancel();
      heightAnimationRef.current = null;
      const canAnimate =
        animate && Math.abs(from - target) > 0.5 && !prefersReducedMotion() && typeof content.animate === "function";
      if (canAnimate) {
        const style = getComputedStyle(content);
        const duration = parseMotionDuration(style.getPropertyValue("--motion-duration-shape")) || 420;
        const easing = style.getPropertyValue("--motion-easing-shape").trim() || "ease";
        heightAnimationRef.current = content.animate([{ height: `${from}px` }, { height: `${target}px` }], {
          duration,
          easing,
          fill: "both",
        });
      }
      content.style.height = `${target}px`;
    };

    if (!panelReady) {
      if (reservedHeightRef.current) commitHeight(reservedHeightRef.current, false);
      return;
    }

    // 核对页签内部是「表格自己滚」：panel 的高度只等于当前视口，量不出表格的自然高度，
    // 就按 max-height 给足；清单与背景量第一个 section（它是自然高度，不随滚动容器拉伸）。
    const section = panel.firstElementChild;
    const natural =
      activeTab === "check" && check.data !== null
        ? Math.max(0, maxHeight - chrome)
        : section instanceof HTMLElement
          ? section.offsetHeight + bodyPadding
          : panel.scrollHeight + bodyPadding;
    const target = Math.ceil(chrome + Math.min(natural, Math.max(0, maxHeight - chrome)));
    commitHeight(target, reservedHeightRef.current !== null);
    reservedHeightRef.current = target;
  });

  useEffect(
    () => () => {
      heightAnimationRef.current?.cancel();
      panelAnimationRef.current?.cancel();
    },
    [],
  );

  useEffect(() => {
    const clearHeight = () => {
      heightAnimationRef.current?.cancel();
      heightAnimationRef.current = null;
      if (contentRef.current) contentRef.current.style.height = "";
    };
    window.addEventListener("resize", clearHeight);
    return () => window.removeEventListener("resize", clearHeight);
  }, []);

  useEffect(() => {
    if (!open) setActiveTab("inventory");
  }, [open]);

  const objectiveText = objectiveTimeframe
    ? timeframeOptionLabel(objectiveTimeframe)
    : analysisTimeframe === "1w"
      ? t("无（已是最高档）")
      : t("无");
  const referenceText = referenceTimeframes.length
    ? referenceTimeframes.map((timeframe) => timeframeOptionLabel(timeframe)).join(" / ")
    : t("无");

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={t("技术输入")}
      contentClassName="technical-inputs-modal"
      bodyClassName="technical-inputs-modal__body"
      bodyScrollable={false}
      contentRef={contentRef}
      footer={
        <Button type="button" size="compact" onClick={() => onOpenChange(false)}>
          {t("完成", undefined, "modal.done")}
        </Button>
      }
      subheader={
        <CapsuleTabs
          ariaLabel={t("技术输入视图")}
          idPrefix="technical-inputs"
          items={TABS.map((tab) => ({ ...tab, label: t(tab.label) }))}
          onValueChange={setActiveTab}
          value={activeTab}
        />
      }
    >
      {activeTab === "inventory" ? (
        <section
          aria-labelledby="technical-inputs-tab-inventory"
          className="technical-inputs-modal__panel"
          id="technical-inputs-panel-inventory"
          ref={panelRef}
          role="tabpanel"
        >
          <div className="overlay-section" role="region" aria-label={t("注入清单")}>
            <dl className="overlay-input-context" role="group" aria-label={t("本次分析上下文")}>
              <div>
                <dt>{t("分析主周期")}</dt>
                <dd>{timeframeOptionLabel(analysisTimeframe)}</dd>
              </div>
              <div>
                <dt>{t("目标周期")}</dt>
                <dd>{objectiveText}</dd>
              </div>
              <div>
                <dt>{t("参考周期")}</dt>
                <dd>{referenceText}</dd>
              </div>
              <div>
                <dt>{t("指标方案")}</dt>
                <dd>
                  {indicatorMode === "custom"
                    ? t("自定义方案（{count} 项）", { count: activeSpecs.length })
                    : t("流派预设 · {preset}（{count} 项）", { preset: presetLabel, count: activeSpecs.length })}
                </dd>
              </div>
              <div>
                <dt>{t("注入块")}</dt>
                <dd>{t("{count} 块", { count: TECHNICAL_INPUT_ITEMS.length })}</dd>
              </div>
            </dl>
            <div className="overlay-input-groups">
              {INPUT_GROUPS.map((group) => {
                const audience = technicalInputGroupAudience(group.items);
                return (
                  <section className="overlay-input-group" key={group.label}>
                    <div className="overlay-input-group__head">
                      <strong>{t(group.label)}</strong>
                      <span className="overlay-input-group__meta">
                        {audience ? `${t(TECHNICAL_INPUT_AUDIENCE_LABELS[audience])} · ` : ""}
                        {t("{count} 块", { count: group.items.length })}
                      </span>
                    </div>
                    <ul className="overlay-input-list">
                      {group.items.map((item) => {
                        const dynamicMembers =
                          item.key === "indicator_readings"
                            ? activeSpecs.length > 0
                              ? activeSpecs.map(formatIndicatorSpecLabel).join(" · ")
                              : t("纯裸 K（本次不注入技术指标，仅保留价格结构与量价底座）")
                            : t(item.members);
                        return (
                          <li key={item.key} className="overlay-input-row" data-testid={`input-row-${item.key}`}>
                            <span className="overlay-input-row__name">{t(item.label)}</span>
                            <span className="overlay-input-row__members">{dynamicMembers}</span>
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                );
              })}
            </div>
          </div>
        </section>
      ) : null}

      {activeTab === "facts" ? (
        <section
          aria-labelledby="technical-inputs-tab-facts"
          className="technical-inputs-modal__panel"
          id="technical-inputs-panel-facts"
          ref={panelRef}
          role="tabpanel"
        >
          <div className="overlay-section" role="region" aria-label={t("客观背景")}>
            <ObjectiveFactsPanel facts={facts} timeframes={backgroundTimeframes} />
          </div>
        </section>
      ) : null}

      {activeTab === "check" ? (
        <section
          aria-labelledby="technical-inputs-tab-check"
          className="technical-inputs-modal__panel technical-inputs-modal__panel--check"
          id="technical-inputs-panel-check"
          ref={panelRef}
          role="tabpanel"
        >
          <div className="overlay-section" role="region" aria-label={t("数据核对")}>
            <div className="overlay-section__head">
              <strong>{t("指标检查")}</strong>
              <span>
                {t("检查对象 {target} · {mode}", {
                  target: checkTarget,
                  mode: indicatorMode === "custom" ? t("自定义方案") : `${t("流派预设")} · ${presetLabel}`,
                })}
              </span>
            </div>
            <IndicatorCheckTable flush state={check} />
          </div>
        </section>
      ) : null}
    </Modal>
  );
}
