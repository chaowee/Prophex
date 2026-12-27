import { type IndicatorMode, type IndicatorPresetId } from "@/generated/gateway-contracts";
import { formatErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { PositionGroup } from "@/ui/domains/trading-profile/trading-profile-types";
import {
  ANALYSIS_PRESET_OPTIONS,
  DEFAULT_ANALYSIS_CUSTOM_INDICATORS,
} from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import {
  formatIndicatorSpecLabel,
  type IndicatorSpecPayload,
} from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import { Button } from "@/ui/primitives/button/Button";
import { SegmentedControl } from "@/ui/primitives/segmented-control/SegmentedControl";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { stripEmphasis } from "@/ui/domains/report/report-emphasis-parse";
import { formatReportCompactSummary } from "./report-row-meta";

/**
 * 右栏「本次分析」：指标方案（流派预设 / 自定义方案）、仓位输入与参考历史报告。
 */
export function AnalysisRunSection({
  position,
  disabled,
  indicatorMode = "preset",
  onIndicatorModeChange,
  indicatorPreset = "balanced",
  onIndicatorPresetChange,
  customIndicators = DEFAULT_ANALYSIS_CUSTOM_INDICATORS,
  onOpenCustomIndicators,
  reference,
  referenceError,
  onRetryReference,
  onOpenHistory,
  onClearHistory,
  onOpenTechnicalInputs,
}: {
  position: PositionGroup;
  disabled: boolean;
  indicatorMode?: IndicatorMode;
  onIndicatorModeChange?: (mode: IndicatorMode) => void;
  indicatorPreset?: IndicatorPresetId;
  onIndicatorPresetChange?: (preset: IndicatorPresetId) => void;
  customIndicators?: readonly IndicatorSpecPayload[];
  onOpenCustomIndicators?: () => void;
  reference: ReportRecordResponse | undefined;
  referenceError: ErrorFact | null;
  onRetryReference: () => void;
  onOpenHistory: () => void;
  onClearHistory: () => void;
  onOpenTechnicalInputs: () => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const plainThesis = reference?.summary?.thesis ? stripEmphasis(reference.summary.thesis).trim() : "";
  const referenceHeadline = reference ? formatReportCompactSummary(reference, { language }) : "";
  const referenceDisplay =
    referenceHeadline && plainThesis
      ? `${referenceHeadline} · ${plainThesis}`
      : referenceHeadline || plainThesis || t("未提供摘要。");

  const activePresetOption =
    ANALYSIS_PRESET_OPTIONS.find((item) => item.id === indicatorPreset) ?? ANALYSIS_PRESET_OPTIONS[0]!;
  const customPreview =
    customIndicators.slice(0, 5).map(formatIndicatorSpecLabel).join(" / ") +
    (customIndicators.length > 5 ? ` +${customIndicators.length - 5}` : "");
  const presetSummary = t(activePresetOption.summary);
  const customSummary =
    customIndicators.length === 0
      ? t("0 项技术指标 · 本次按纯裸 K 结构与量价底座运行")
      : t("已配置 {count} 项：{names}", { count: customIndicators.length, names: customPreview });
  const isPresetMode = indicatorMode === "preset";

  return (
    <section aria-label={t("本次分析")} className="analysis-toolbar__group analysis-run-section">
      <div className="analysis-run-section__header">
        <span className="analysis-run-section__title type-title-sm">{t("本次分析")}</span>
        <Button type="button" size="dense" variant="quiet" disabled={disabled} onClick={onOpenTechnicalInputs}>
          {t("技术输入")}
        </Button>
      </div>

      <div className="analysis-run-section__block">
        <div className="analysis-run-section__group-row">
          <span className="analysis-run-section__group-title">{t("指标方案")}</span>
          {indicatorMode === "custom" && onOpenCustomIndicators ? (
            <Button
              aria-haspopup="dialog"
              data-testid="open-custom-indicators"
              disabled={disabled}
              onClick={onOpenCustomIndicators}
              size="dense"
              type="button"
              variant="quiet"
            >
              {t("配置指标")}
            </Button>
          ) : null}
        </div>
        <SegmentedControl
          ariaLabel={t("指标方案")}
          disabled={disabled}
          onValueChange={(next) => onIndicatorModeChange?.(next === "custom" ? "custom" : "preset")}
          options={[
            { value: "preset", label: t("流派预设") },
            { value: "custom", label: t("自定义方案") },
          ]}
          size="compact"
          value={indicatorMode}
        />
        <div className="analysis-indicator-schemes">
          <div
            aria-hidden={isPresetMode ? undefined : true}
            className={`analysis-indicator-scheme${isPresetMode ? " is-active" : ""}`}
            inert={isPresetMode ? undefined : true}
          >
            <div className="analysis-preset-grid" role="group" aria-label={t("流派预设")}>
              {ANALYSIS_PRESET_OPTIONS.map((option) => (
                <button
                  key={option.id}
                  aria-pressed={indicatorPreset === option.id}
                  className={`analysis-preset-option${indicatorPreset === option.id ? " is-active" : ""}`}
                  data-testid={`analysis-preset-${option.id}`}
                  disabled={disabled}
                  onClick={() => onIndicatorPresetChange?.(option.id)}
                  type="button"
                >
                  {t(option.label)}
                </button>
              ))}
            </div>
            <p
              className="analysis-run-section__status type-body-xs"
              data-testid={isPresetMode ? "analysis-indicator-summary" : undefined}
            >
              {presetSummary}
            </p>
          </div>
          <div
            aria-hidden={isPresetMode ? true : undefined}
            className={`analysis-indicator-scheme${isPresetMode ? "" : " is-active"}`}
            inert={isPresetMode ? true : undefined}
          >
            <p
              className="analysis-run-section__status type-body-xs"
              data-testid={isPresetMode ? undefined : "analysis-indicator-summary"}
            >
              {customSummary}
            </p>
          </div>
        </div>
      </div>

      <div className="analysis-run-section__divider" />

      <div className="analysis-run-section__block">
        <div className="analysis-run-section__group-row">
          <span className="analysis-run-section__group-title">{t("仓位计算")}</span>
          {position.accountCapital.trim() !== "" ? (
            <Button disabled={disabled} onClick={position.clear} size="dense" variant="quiet">
              {t("清除本金")}
            </Button>
          ) : null}
        </div>

        <div className="analysis-run-fields-grid">
          <div className="analysis-run-field">
            <div className="analysis-run-field__meta">
              <span className="analysis-run-field__label type-label-sm">{t("本次本金")}</span>
            </div>
            <div className="analysis-run-field__control">
              <TextInput
                aria-label={t("本次本金")}
                className="analysis-run-field__input type-data-md"
                disabled={disabled}
                inputMode="decimal"
                onChange={(event) => position.setAccountCapital(event.target.value)}
                placeholder={t("例如 10,000")}
                size="dense"
                type="text"
                value={position.accountCapital}
              />
              <span className="analysis-run-field__unit type-data-xs" aria-hidden="true">
                USDT
              </span>
            </div>
          </div>

          <div className="analysis-run-field">
            <div className="analysis-run-field__meta">
              <span className="analysis-run-field__label type-label-sm">{t("本次单笔风险")}</span>
            </div>
            <div className="analysis-run-field__control">
              <TextInput
                aria-label={t("本次单笔风险百分数")}
                className="analysis-run-field__input type-data-md"
                disabled={disabled}
                inputMode="decimal"
                onChange={(event) => position.setRiskPerTrade(event.target.value)}
                size="dense"
                type="text"
                value={position.riskPerTrade}
              />
              <span className="analysis-run-field__unit type-data-xs" aria-hidden="true">
                %
              </span>
            </div>
          </div>
        </div>

        {position.riskDefaultMissing ? (
          <p className="analysis-run-section__status type-body-xs" role="status">
            {t("默认风险这次没读到：本次使用 {value}%，可在这里直接改。", { value: position.defaultRisk })}
          </p>
        ) : null}

        {position.state === "invalid" ? (
          <p className="analysis-run-section__error type-body-xs" role="alert">
            {position.accountCapital.trim() === ""
              ? t("本次单笔风险需为 0–100 之间的有效数字。")
              : t("本次本金与单笔风险都要是有效数字（风险 0–100）；或清空本金以不启用仓位计算。")}
          </p>
        ) : null}
      </div>

      <div className="analysis-run-section__divider" />

      <div className="analysis-run-section__block">
        <div className="analysis-support-row analysis-run-section__reference">
          <div className="analysis-support-row__copy">
            <span className="analysis-support-row__label">{t("本次参考的历史报告")}</span>
            {reference ? (
              <span
                className="analysis-support-row__value"
                data-testid="reference-report-summary"
                title={referenceHeadline && plainThesis ? `${referenceHeadline} — ${plainThesis}` : referenceDisplay}
              >
                {referenceDisplay}
              </span>
            ) : null}
            {referenceError ? (
              <span className="analysis-support-row__error" data-testid="reference-report-error" role="alert">
                {t("本次参考的历史报告没读到：{detail}", { detail: formatErrorFact(referenceError) })}
                <Button size="dense" variant="quiet" onClick={onRetryReference}>
                  {t("重试")}
                </Button>
              </span>
            ) : null}
          </div>
          <div className="analysis-support-row__actions">
            <Button
              aria-haspopup="dialog"
              disabled={disabled}
              onClick={onOpenHistory}
              size="dense"
              type="button"
              variant="quiet"
            >
              {reference ? t("更换") : t("选择")}
            </Button>
            {reference || referenceError ? (
              <Button disabled={disabled} onClick={onClearHistory} size="dense" type="button" variant="quiet">
                {t("清除")}
              </Button>
            ) : null}
          </div>
        </div>
      </div>
    </section>
  );
}
