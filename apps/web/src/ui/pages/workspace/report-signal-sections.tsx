import { ChevronRight } from "lucide-react";

import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import {
  formatDirectionLabel,
  formatPersonaLabel,
  formatSignalCategory,
  formatSignalDirectionLabel,
  formatSignalIndicator,
  formatSignalStrength,
} from "@/ui/lib/presentation";

import type { OutputLanguage, SignalCategory } from "@/generated/gateway-contracts";
import type { SignalEventResponse } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatReportNumber } from "@/ui/domains/report/report-numbers";
import { formatJudgeSelectedPlanLabel } from "./report-structure-labels";

const SIGNAL_CATEGORY_ORDER: SignalCategory[] = ["trend", "momentum", "structure", "volume", "sentiment"];

function signalBadgeModifier(direction: string): "bullish" | "bearish" | "neutral" {
  const normalized = direction.toLowerCase();
  if (normalized === "bullish" || normalized === "long") return "bullish";
  if (normalized === "bearish" || normalized === "short") return "bearish";
  return "neutral";
}

function personaDirectionStampClass(direction: string): string {
  const modifier = signalBadgeModifier(direction);
  if (modifier === "bullish") return "report-page__dir-stamp report-page__dir-stamp--bull";
  if (modifier === "bearish") return "report-page__dir-stamp report-page__dir-stamp--bear";
  return "report-page__dir-stamp report-page__dir-stamp--neutral";
}

/** 能量条：色=方向、宽度=强度。左栏明细与右栏"关键读数"共用这一个形状。 */
export function SignalMeter({ direction, strength }: { direction: string; strength?: string | null }) {
  const language = useUiLanguage();
  return (
    <span
      className={`report-rail__signal-meter report-rail__signal-meter--${signalBadgeModifier(direction)}`}
      data-strength={strength ?? "none"}
      data-testid="report-signal-meter"
    >
      <span className="report-rail__signal-meter-label">{formatSignalDirectionLabel(direction, language)}</span>
      <span aria-hidden="true" className="report-rail__signal-meter-fill" />
    </span>
  );
}

export function SignalEventRail({
  events,
  contentLanguage,
}: {
  events: ReportRecordResponse["signal_events"];
  contentLanguage?: OutputLanguage;
}) {
  const t = useT();
  if (!events?.length) return null;
  const bullish = events.filter((event) => event.direction === "bullish").length;
  const bearish = events.filter((event) => event.direction === "bearish").length;
  const neutral = events.length - bullish - bearish;
  const groups = SIGNAL_CATEGORY_ORDER.map((category) => ({
    category,
    items: events.filter((event) => event.category === category),
  })).filter((group) => group.items.length > 0);
  return (
    <section className="report-page__rail-section" aria-label={t("信号事件流")}>
      <div className="report-page__section-head">
        <h4>{t("信号事件流")}</h4>
        <span className="report-page__section-count">
          {t(
            "{count} 条 · {bullish} 多 / {bearish} 空 / {neutral} 中性",
            {
              count: events.length,
              bullish,
              bearish,
              neutral,
            },
            events.length === 1 ? "report.signal_items.one" : undefined,
          )}
        </span>
      </div>
      <div className="report-rail__signal-groups">
        {groups.map((group) => (
          <SignalGroup
            key={group.category}
            category={group.category}
            contentLanguage={contentLanguage}
            items={group.items}
          />
        ))}
      </div>
    </section>
  );
}

function SignalGroup({
  category,
  items,
  contentLanguage,
}: {
  category: SignalCategory;
  items: SignalEventResponse[];
  contentLanguage?: OutputLanguage;
}) {
  const t = useT();
  const language = useUiLanguage();
  const bullish = items.filter((event) => event.direction === "bullish").length;
  const bearish = items.filter((event) => event.direction === "bearish").length;
  const neutral = items.length - bullish - bearish;
  return (
    <details className="report-rail__signal-group" data-testid="report-signal-group">
      <summary>
        {/* flex 布局的 <summary> 不会渲染原生三角，收起后就看不出这一块还能展开，
            所以展开指示要显式画出来（svg 由 [open] 旋转，jsdom 与真实浏览器都按同一属性走）。 */}
        <ChevronRight
          aria-hidden="true"
          className="report-rail__signal-chevron"
          data-testid="report-signal-chevron"
          size={12}
          strokeWidth={2}
        />
        <strong>{formatSignalCategory(category, language)}</strong>
        <span>{t("{bullish} 多 / {bearish} 空 / {neutral} 中性", { bullish, bearish, neutral })}</span>
      </summary>
      <ul className="report-rail__signal-list">
        {items.map((event) => (
          <li key={event.indicator} className="report-rail__signal-row">
            <span className="report-rail__signal-name">{formatSignalIndicator(event.indicator, language)}</span>
            <SignalMeter direction={event.direction} strength={event.strength} />
            <span className="report-rail__signal-strength">{formatSignalStrength(event.strength, language)}</span>
            {event.value ? <span className="report-rail__signal-value">{formatReportNumber(event.value)}</span> : null}
            <p className="report-rail__signal-basis" lang={contentLanguage}>
              {event.basis}
            </p>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** 流程里展示的一手五角色顺序：没出卡的角色即为本轮未交观点。 */
const PERSONA_ORDER = ["Technical", "Sentiment", "Long", "Short", "Judge"];

export function PersonaViewsRail({
  views,
  plans,
  contentLanguage,
}: {
  views: ReportRecordResponse["persona_views"];
  plans?: ReportRecordResponse["execution_plans"];
  contentLanguage?: OutputLanguage;
}) {
  const t = useT();
  const language = useUiLanguage();
  if (!views?.length) return null;
  const missing = PERSONA_ORDER.filter((persona) => !views.some((view) => view.persona === persona));
  return (
    <section className="report-page__rail-section" aria-label={t("各方观点")}>
      <div className="report-page__section-head">
        <h4>{t("各方观点")}</h4>
        <span className="report-page__section-count">{t("{count} 条", { count: views.length })}</span>
      </div>
      <div className="report-rail__persona-notes">
        <p className="report-page__note">{t("百分比是各方自评，不可横向比较。")}</p>
        <p className="report-page__note">
          {t("来源是提示词路径，不是可回放的原文；报告不保存 appendix / market_facts。")}
        </p>
        {missing.length > 0 ? (
          <p className="report-page__note" data-testid="report-persona-missing">
            {t("本轮未包含：{personas}", {
              personas: joinList(
                language,
                missing.map((persona) => formatPersonaLabel(persona, language)),
              ),
            })}
          </p>
        ) : null}
      </div>
      <div className="report-rail__persona-list">
        {views.map((view) => {
          const selectedPlanLabel = formatJudgeSelectedPlanLabel(view.selected_plan, plans, language);
          const verdictMeta = [
            view.winner ? t("裁决胜出：{winner}", { winner: formatDirectionLabel(view.winner, language) }) : null,
            selectedPlanLabel ? t("选定方案：{plan}", { plan: selectedPlanLabel }) : null,
          ].filter((part): part is string => Boolean(part));
          const showReasoning =
            Boolean(view.reasoning?.trim()) && view.reasoning?.trim() !== (view.summary_short ?? "").trim();
          return (
            <details key={view.persona} className="report-rail__persona-card" data-testid="report-persona-card">
              <summary className="report-rail__persona-card-head">
                <ChevronRight
                  aria-hidden="true"
                  className="report-rail__persona-chevron"
                  data-testid="report-persona-chevron"
                  size={12}
                  strokeWidth={2}
                />
                <strong>{formatPersonaLabel(view.persona, language)}</strong>
                <span className={personaDirectionStampClass(view.direction)}>
                  <span aria-hidden="true" className="report-page__dir-dot" />
                  {formatSignalDirectionLabel(view.direction, language)}
                </span>
                {typeof view.confidence === "number" ? (
                  <em className="report-rail__persona-confidence">{Math.round(view.confidence * 100)}%</em>
                ) : null}
              </summary>
              {verdictMeta.length > 0 ? (
                <p className="report-page__note" data-testid="report-persona-verdict">
                  {verdictMeta.join(" · ")}
                </p>
              ) : null}
              {view.summary_short ? (
                <p className="report-rail__persona-summary" lang={contentLanguage}>
                  {view.summary_short}
                </p>
              ) : null}
              {showReasoning ? (
                <p
                  className="report-rail__persona-summary"
                  data-testid="report-persona-reasoning"
                  lang={contentLanguage}
                >
                  {view.reasoning}
                </p>
              ) : null}
              {view.bull_fatal_flaw || view.bear_fatal_flaw ? (
                <ul className="report-rail__persona-risks" data-testid="report-persona-fatal-flaws">
                  {view.bull_fatal_flaw ? (
                    <li lang={contentLanguage}>{t("多头致命硬伤：{detail}", { detail: view.bull_fatal_flaw })}</li>
                  ) : null}
                  {view.bear_fatal_flaw ? (
                    <li lang={contentLanguage}>{t("空头致命硬伤：{detail}", { detail: view.bear_fatal_flaw })}</li>
                  ) : null}
                </ul>
              ) : null}
              {view.key_points.length > 0 ? (
                <ul className="report-rail__persona-points">
                  {view.key_points.map((point, index) => (
                    <li key={`${point.point}-${index}`}>
                      <span lang={contentLanguage}>{point.point}</span>
                      {point.evidence ? <span className="report-rail__persona-source">{point.evidence}</span> : null}
                    </li>
                  ))}
                </ul>
              ) : null}
              {view.risks.length > 0 ? (
                <ul className="report-rail__persona-risks">
                  {view.risks.map((risk, index) => (
                    <li key={`${risk}-${index}`} lang={contentLanguage}>
                      {risk}
                    </li>
                  ))}
                </ul>
              ) : null}
            </details>
          );
        })}
      </div>
    </section>
  );
}
