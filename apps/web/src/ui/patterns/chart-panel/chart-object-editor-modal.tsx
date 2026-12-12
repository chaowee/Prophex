import { useEffect, useRef, useState } from "react";

import { ANALYSIS_TIMEFRAMES } from "@/generated/gateway-contracts";
import { defineZhLabels, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { TextInput } from "@/ui/primitives/text-input/TextInput";
import { Textarea } from "@/ui/primitives/textarea/Textarea";
import { rawDesignTokens } from "@/ui/tokens/raw";

import type { ChartAsset } from "./chart-types";
import { timeframesAtOrBelow } from "./chart-utils";
import { DEFAULT_DRAWING_COLOR } from "./drawing-style";

const ASSET_NOTE_MAX_LENGTH = 2000;
const CHART_COLOURS = rawDesignTokens.color.chart;

const COLOUR_LABELS = defineZhLabels({
  green: "绿",
  red: "红",
  grey: "灰",
  amber: "琥珀",
  purple: "紫",
  blue: "蓝",
  rose: "玫红",
  cyan: "青",
  fallback: "色 {index}",
});

const INDICATOR_LINE_LABELS = [
  COLOUR_LABELS.amber,
  COLOUR_LABELS.purple,
  COLOUR_LABELS.blue,
  COLOUR_LABELS.rose,
  COLOUR_LABELS.cyan,
];

const ASSET_COLOUR_OPTIONS: Array<{
  color: string;
  labelKey: string;
  labelParams?: Record<string, string | number>;
}> = [
  { color: CHART_COLOURS.up, labelKey: COLOUR_LABELS.green },
  { color: CHART_COLOURS.down, labelKey: COLOUR_LABELS.red },
  { color: CHART_COLOURS.flat, labelKey: COLOUR_LABELS.grey },
  ...CHART_COLOURS.indicatorLines.map((color: string, index: number) => ({
    color,
    labelKey: INDICATOR_LINE_LABELS[index] ?? COLOUR_LABELS.fallback,
    labelParams: INDICATOR_LINE_LABELS[index] ? undefined : { index: index + 1 },
  })),
];

export type ChartAssetEditPatch = {
  lineType: "solid" | "dashed";
  note: string | null;
  color: string;
  anchorPrices?: string[];
  visibilityMode?: "all" | "timeframe_restricted";
  visibilityTimeframes?: string[];
};

function resolveAssetEditPatch(object: ChartAsset): ChartAssetEditPatch {
  const style = object.style;
  return {
    lineType: style.lineType === "dashed" ? "dashed" : "solid",
    note: object.note ?? "",
    color: typeof style.color === "string" && style.color ? style.color : DEFAULT_DRAWING_COLOR,
    anchorPrices: object.anchors.map((anchor) => anchor.price ?? ""),
    visibilityMode: object.visibility_mode === "timeframe_restricted" ? "timeframe_restricted" : "all",
    visibilityTimeframes: [...object.visibility_timeframes],
  };
}

function anchorFieldLabel(kind: ChartAsset["kind"], index: number, total: number, t: ReturnType<typeof useT>): string {
  if (kind === "horizontal_line" || total === 1) return t("锚点价格");
  if (kind === "risk_reward") {
    if (index === 0) return t("入场价格");
    if (index === 1) return t("目标价格");
    if (index === 2) return t("止损价格");
  }
  return t("锚点 {index} 价格", { index: index + 1 });
}

interface ChartAssetEditorModalProps {
  object: ChartAsset | null;
  timeframe?: string;
  onOpenChange: (open: boolean) => void;
  onSubmit: (patch: ChartAssetEditPatch) => void;
}

export function ChartAssetEditorModal({
  object,
  timeframe = "1h",
  onOpenChange,
  onSubmit,
}: ChartAssetEditorModalProps) {
  const t = useT();
  const language = useUiLanguage();
  const [draft, setDraft] = useState<ChartAssetEditPatch | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const objectRef = useRef(object);
  objectRef.current = object;
  const assetId = object?.asset_id ?? null;

  useEffect(() => {
    setDraft(objectRef.current ? resolveAssetEditPatch(objectRef.current) : null);
    setValidationError(null);
  }, [assetId]);

  const handleSubmit = () => {
    if (!draft) return;
    const prices = draft.anchorPrices ?? [];
    for (const raw of prices) {
      const trimmed = raw.trim();
      const num = Number(trimmed);
      if (!trimmed || !Number.isFinite(num) || num <= 0) {
        setValidationError(t("价格无效：请输入大于 0 的有限数值。"));
        return;
      }
    }
    if (
      draft.visibilityMode === "timeframe_restricted" &&
      (!draft.visibilityTimeframes || draft.visibilityTimeframes.length === 0)
    ) {
      setValidationError(t("请至少勾选一个可见周期，或切换为全周期可见。"));
      return;
    }
    setValidationError(null);
    onSubmit({
      ...draft,
      anchorPrices: prices.map((price) => price.trim()),
    });
  };

  const lowerOrEqualSet = timeframesAtOrBelow(timeframe);
  const isLowerOrEqualPreset =
    draft?.visibilityMode === "timeframe_restricted" &&
    draft.visibilityTimeframes?.length === lowerOrEqualSet.length &&
    lowerOrEqualSet.every((tf) => draft.visibilityTimeframes?.includes(tf));

  return (
    <Modal
      description={t("提交后立即保存。")}
      footer={
        <>
          <Button size="compact" variant="quiet" onClick={() => onOpenChange(false)}>
            {t("取消")}
          </Button>
          <Button
            data-testid="object-editor-submit"
            disabled={draft === null}
            onClick={handleSubmit}
            size="compact"
            variant="solid"
          >
            {t("保存修改")}
          </Button>
        </>
      }
      onOpenChange={onOpenChange}
      open={object !== null}
      title={t("编辑图层")}
    >
      {draft && object ? (
        <div className="chart-object-editor">
          <Textarea
            aria-label={t("图层备注")}
            data-testid="object-editor-note"
            maxLength={ASSET_NOTE_MAX_LENGTH}
            onChange={(event) => setDraft({ ...draft, note: event.target.value })}
            placeholder={t("写下这个图层的判断依据、触发条件或失效原因。")}
            rows={3}
            value={draft.note ?? ""}
          />
          {draft.anchorPrices && draft.anchorPrices.length > 0 && object.kind !== "vertical_line" ? (
            <section className="chart-object-editor__group">
              <h4 className="chart-object-editor__group-title">{t("精确价格")}</h4>
              <div className="chart-object-editor__prices">
                {draft.anchorPrices.map((priceValue, idx) => {
                  const label = anchorFieldLabel(object.kind, idx, draft.anchorPrices!.length, t);
                  return (
                    <label key={`anchor-price-${idx}`} className="chart-object-editor__price-field">
                      <span className="type-label-sm">{label}</span>
                      <TextInput
                        aria-label={label}
                        className="type-data-md"
                        data-testid={`object-editor-price-${idx}`}
                        inputMode="decimal"
                        value={priceValue}
                        onChange={(event) => {
                          const next = [...draft.anchorPrices!];
                          next[idx] = event.target.value;
                          setDraft({ ...draft, anchorPrices: next });
                        }}
                      />
                    </label>
                  );
                })}
              </div>
            </section>
          ) : null}
          <section className="chart-object-editor__group">
            <h4 className="chart-object-editor__group-title">{t("颜色")}</h4>
            <div className="chart-object-editor__swatches">
              {ASSET_COLOUR_OPTIONS.map((option) => {
                const label = t(option.labelKey, option.labelParams);
                return (
                  <button
                    aria-label={t("颜色 {color}", { color: label })}
                    aria-pressed={draft.color === option.color}
                    className="chart-object-editor__swatch"
                    data-testid={`object-editor-color-${label}`}
                    key={option.color}
                    onClick={() => setDraft({ ...draft, color: option.color })}
                    style={{ background: option.color }}
                    type="button"
                  />
                );
              })}
            </div>
          </section>
          <section className="chart-object-editor__group">
            <h4 className="chart-object-editor__group-title">{t("线型")}</h4>
            <div className="chart-object-editor__line-types">
              <Button
                aria-pressed={draft.lineType === "solid"}
                data-testid="object-editor-line-solid"
                onClick={() => setDraft({ ...draft, lineType: "solid" })}
                size="dense"
                variant={draft.lineType === "solid" ? "solid" : "ghost"}
              >
                {t("实线")}
              </Button>
              <Button
                aria-pressed={draft.lineType === "dashed"}
                data-testid="object-editor-line-dashed"
                onClick={() => setDraft({ ...draft, lineType: "dashed" })}
                size="dense"
                variant={draft.lineType === "dashed" ? "solid" : "ghost"}
              >
                {t("虚线")}
              </Button>
            </div>
          </section>
          <section className="chart-object-editor__group">
            <h4 className="chart-object-editor__group-title">{t("可见周期")}</h4>
            <div className="chart-object-editor__line-types">
              <Button
                aria-pressed={draft.visibilityMode !== "timeframe_restricted"}
                data-testid="object-editor-vis-all"
                onClick={() => setDraft({ ...draft, visibilityMode: "all", visibilityTimeframes: [] })}
                size="dense"
                variant={draft.visibilityMode !== "timeframe_restricted" ? "solid" : "ghost"}
              >
                {t("全周期可见")}
              </Button>
              <Button
                aria-pressed={isLowerOrEqualPreset}
                data-testid="object-editor-vis-le"
                onClick={() =>
                  setDraft({
                    ...draft,
                    visibilityMode: "timeframe_restricted",
                    visibilityTimeframes: lowerOrEqualSet,
                  })
                }
                size="dense"
                variant={isLowerOrEqualPreset ? "solid" : "ghost"}
              >
                {t("仅 <= {timeframe}", { timeframe: formatTimeframeLabel(timeframe, language) })}
              </Button>
              <Button
                aria-pressed={draft.visibilityMode === "timeframe_restricted" && !isLowerOrEqualPreset}
                data-testid="object-editor-vis-custom"
                onClick={() =>
                  setDraft({
                    ...draft,
                    visibilityMode: "timeframe_restricted",
                    visibilityTimeframes:
                      draft.visibilityTimeframes && draft.visibilityTimeframes.length > 0
                        ? draft.visibilityTimeframes
                        : [timeframe],
                  })
                }
                size="dense"
                variant={draft.visibilityMode === "timeframe_restricted" && !isLowerOrEqualPreset ? "solid" : "ghost"}
              >
                {t("自定义周期")}
              </Button>
            </div>
            {draft.visibilityMode === "timeframe_restricted" ? (
              <div className="chart-object-editor__timeframes" role="group" aria-label={t("选择可见周期")}>
                {ANALYSIS_TIMEFRAMES.map((tf) => {
                  const checked = draft.visibilityTimeframes?.includes(tf) ?? false;
                  return (
                    <Button
                      key={tf}
                      aria-pressed={checked}
                      size="dense"
                      variant={checked ? "solid" : "ghost"}
                      onClick={() => {
                        const current = new Set(draft.visibilityTimeframes ?? []);
                        if (current.has(tf)) current.delete(tf);
                        else current.add(tf);
                        setDraft({
                          ...draft,
                          visibilityMode: "timeframe_restricted",
                          visibilityTimeframes: ANALYSIS_TIMEFRAMES.filter((item) => current.has(item)),
                        });
                      }}
                    >
                      {formatTimeframeLabel(tf, language)}
                    </Button>
                  );
                })}
              </div>
            ) : null}
          </section>
          {validationError ? (
            <p className="type-label-sm chart-object-editor__error" role="alert">
              {validationError}
            </p>
          ) : null}
        </div>
      ) : null}
    </Modal>
  );
}
