import { Check, Download, RotateCcw, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";

import { MAX_ANALYSIS_CUSTOM_INDICATORS } from "@/generated/gateway-contracts";
import { useT } from "@/ui/lib/i18n/ui-language";
import { dedupeIndicatorSpecs } from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import {
  DEFAULT_INDICATOR_PARAMS,
  INDICATOR_CONFIG,
  INDICATOR_GROUPS,
  formatIndicatorSpecLabel,
  visibleIndicatorSpecs,
  type IndicatorSpecPayload,
} from "@/ui/domains/workspace/chart-panel/chart-panel-runtime";
import {
  EMPTY_INSTANCES,
  type ChartIndicatorInstance,
  type ChartIndicatorKey,
} from "@/ui/domains/workspace/chart-panel/chart-types";
import { IndicatorParamsInput } from "@/ui/domains/workspace/chart-panel/indicator-params-input";
import { INDICATOR_SEARCH_LABELS } from "@/ui/domains/workspace/chart-panel/indicator-param-schema";
import { Button } from "@/ui/primitives/button";
import { Modal } from "@/ui/primitives/modal/Modal";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

function sameParams(left: readonly number[], right: readonly number[]): boolean {
  return left.length === right.length && left.every((val, idx) => val === right[idx]);
}

function matchesQuery(key: ChartIndicatorKey, query: string, t: ReturnType<typeof useT>): boolean {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return true;
  const config = INDICATOR_CONFIG[key];
  const label = (config.label ?? config.name).toLowerCase();
  if (label.includes(normalized) || key.toLowerCase().includes(normalized)) return true;
  return INDICATOR_SEARCH_LABELS[key].some(
    (alias) => alias.toLowerCase().includes(normalized) || t(alias).toLowerCase().includes(normalized),
  );
}

interface AnalysisCustomIndicatorsModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  disabled?: boolean;
  specs: readonly IndicatorSpecPayload[];
  chartIndicatorInstances?: readonly ChartIndicatorInstance[];
  onCommit: (specs: IndicatorSpecPayload[]) => void;
}

export function AnalysisCustomIndicatorsModal({
  open,
  onOpenChange,
  disabled = false,
  specs,
  chartIndicatorInstances = EMPTY_INSTANCES,
  onCommit,
}: AnalysisCustomIndicatorsModalProps) {
  const t = useT();
  const [query, setQuery] = useState("");
  const [capNotice, setCapNotice] = useState<string | null>(null);
  const activeTypes = new Set(specs.map((item) => item.type));
  const chartVisibleSpecs = visibleIndicatorSpecs(chartIndicatorInstances);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setCapNotice(null);
    }
  }, [open]);

  const toggleSpec = (type: ChartIndicatorKey) => {
    if (disabled) return;
    if (activeTypes.has(type)) {
      setCapNotice(null);
      onCommit(
        specs.filter((item) => item.type !== type).map((item) => ({ type: item.type, params: [...item.params] })),
      );
      return;
    }
    if (specs.length >= MAX_ANALYSIS_CUSTOM_INDICATORS) {
      setCapNotice(
        t("单次分析最多配置 {max} 项技术指标；请先取消不常用的指标。", {
          max: MAX_ANALYSIS_CUSTOM_INDICATORS,
        }),
      );
      return;
    }
    setCapNotice(null);
    onCommit([
      ...specs.map((item) => ({ type: item.type, params: [...item.params] })),
      { type, params: [...DEFAULT_INDICATOR_PARAMS[type]] },
    ]);
  };

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={t("自定义分析指标方案")}
      contentClassName="analysis-custom-modal"
      footer={
        <Button type="button" size="compact" onClick={() => onOpenChange(false)}>
          {t("完成", undefined, "modal.done")}
        </Button>
      }
    >
      <div className="analysis-custom-modal__grid" data-testid="analysis-custom-indicators-modal">
        <section aria-label={t("可选指标目录")} className="analysis-custom-modal__catalog">
          <TextInput
            aria-label={t("搜索指标")}
            disabled={disabled}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("搜索指标或别名（如 ADX、BOLL）")}
            value={query}
          />
          {INDICATOR_GROUPS.map((group) => {
            const keys = (Object.keys(INDICATOR_CONFIG) as ChartIndicatorKey[]).filter(
              (key) => INDICATOR_CONFIG[key].group === group.id && matchesQuery(key, query, t),
            );
            if (keys.length === 0) return null;
            return (
              <section aria-label={t(group.label)} key={group.id}>
                <h4 className="chart-panel__indicator-group-title">{t(group.label)}</h4>
                <ul className="chart-panel__indicator-catalog">
                  {keys.map((key) => {
                    const config = INDICATOR_CONFIG[key];
                    const active = activeTypes.has(key);
                    return (
                      <li key={key}>
                        <Button
                          aria-pressed={active}
                          disabled={disabled}
                          leadingIcon={active ? <Check aria-hidden="true" size={13} strokeWidth={2.2} /> : null}
                          onClick={() => toggleSpec(key)}
                          size="dense"
                          trailingIcon={
                            <span className="chart-panel__indicator-params">
                              {DEFAULT_INDICATOR_PARAMS[key].length
                                ? DEFAULT_INDICATOR_PARAMS[key].join(", ")
                                : t("无参数")}
                            </span>
                          }
                          variant={active ? "solid" : "ghost"}
                        >
                          {config.label ?? config.name}
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}
          {INDICATOR_GROUPS.every(
            (group) =>
              !(Object.keys(INDICATOR_CONFIG) as ChartIndicatorKey[]).some(
                (key) => INDICATOR_CONFIG[key].group === group.id && matchesQuery(key, query, t),
              ),
          ) ? (
            <p className="chart-panel__indicator-empty">{t("没有匹配的指标")}</p>
          ) : null}
        </section>

        <section aria-label={t("已选分析指标")} className="analysis-custom-modal__selected">
          <div className="analysis-custom-modal__toolbar">
            <h4 className="chart-panel__indicator-group-title">
              {t("已选（{count}/{max}）", { count: specs.length, max: MAX_ANALYSIS_CUSTOM_INDICATORS })}
            </h4>
            <div className="analysis-custom-modal__actions">
              <Button
                data-testid="import-chart-indicators"
                disabled={disabled || chartVisibleSpecs.length === 0}
                leadingIcon={<Download aria-hidden="true" size={12} />}
                onClick={() => {
                  const imported = dedupeIndicatorSpecs(chartVisibleSpecs);
                  setCapNotice(
                    imported.length < chartVisibleSpecs.length
                      ? t("最多导入 {max} 项，超出部分已截断。", { max: MAX_ANALYSIS_CUSTOM_INDICATORS })
                      : null,
                  );
                  onCommit(imported);
                }}
                size="dense"
                type="button"
                variant="quiet"
              >
                {t("从当前图表导入")}
              </Button>
              <Button
                data-testid="clear-custom-indicators"
                disabled={disabled || specs.length === 0}
                leadingIcon={<Trash2 aria-hidden="true" size={12} />}
                onClick={() => {
                  setCapNotice(null);
                  onCommit([]);
                }}
                size="dense"
                type="button"
                variant="quiet"
              >
                {t("清空（纯裸 K）")}
              </Button>
            </div>
          </div>

          {capNotice ? (
            <p className="chart-panel__indicator-notice" role="status">
              {capNotice}
            </p>
          ) : null}

          {specs.length === 0 ? (
            <p className="chart-panel__indicator-empty">
              {t("当前为 0 指标纯裸 K 模式：本次分析仅注入价格结构、摆动高低点与量价底座。")}
            </p>
          ) : (
            <ul className="chart-panel__indicator-enabled">
              {specs.map((spec) => {
                const defaultParams = DEFAULT_INDICATOR_PARAMS[spec.type];
                const isModified = !sameParams(spec.params, defaultParams);
                const name = formatIndicatorSpecLabel(spec);
                return (
                  <li key={spec.type} className="chart-panel__indicator-instance">
                    <div className="chart-panel__indicator-instance-head">
                      <span className="chart-panel__indicator-instance-name" title={name}>
                        {name}
                      </span>
                      <div className="chart-panel__indicator-instance-tools">
                        {isModified ? (
                          <button
                            type="button"
                            aria-label={t("恢复默认参数 {name}", { name })}
                            disabled={disabled}
                            title={t("恢复默认参数")}
                            onClick={() =>
                              onCommit(
                                specs.map((item) =>
                                  item.type === spec.type ? { type: item.type, params: [...defaultParams] } : item,
                                ),
                              )
                            }
                          >
                            <RotateCcw aria-hidden="true" size={13} />
                          </button>
                        ) : null}
                        <button
                          type="button"
                          aria-label={t("移除 {name}", { name })}
                          disabled={disabled}
                          title={t("移除指标")}
                          onClick={() => toggleSpec(spec.type)}
                        >
                          <X aria-hidden="true" size={13} />
                        </button>
                      </div>
                    </div>
                    <div className="chart-panel__indicator-instance-params">
                      <IndicatorParamsInput
                        disabled={disabled}
                        params={spec.params}
                        type={spec.type}
                        onCommit={(params) =>
                          onCommit(specs.map((item) => (item.type === spec.type ? { type: item.type, params } : item)))
                        }
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <p className="chart-panel__indicator-footnote">
            {t("此处配置不受画布副图数量限制，仅送入分析引擎与数据核对，不会改动看盘图表。")}
          </p>
        </section>
      </div>
    </Modal>
  );
}
