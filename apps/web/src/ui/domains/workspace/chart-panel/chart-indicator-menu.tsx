import { Check, ChevronDown, Eye, EyeOff, RotateCcw } from "lucide-react";
import { forwardRef, useEffect, useRef, useState } from "react";
import type { RefObject } from "react";

import { tWarn, useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import {
  DEFAULT_INDICATOR_PARAMS,
  INDICATOR_CONFIG,
  INDICATOR_GROUPS,
  countIndicatorPanes,
  countVisibleSubPanes,
  indicatorPane,
  instanceShortName,
  toggleIndicatorType,
} from "./chart-panel-runtime";
import type { ChartPopoverDismissReason } from "./chart-panel-view-types";
import { MAX_VISIBLE_SUB_PANES } from "./chart-types";
import type { ChartIndicatorInstance, ChartIndicatorKey } from "./chart-types";
import { IndicatorParamsInput } from "./indicator-params-input";
import { INDICATOR_SEARCH_LABELS } from "./indicator-param-schema";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";

function enabledHeading(instances: ChartIndicatorInstance[]): string {
  if (instances.length === 0) return tWarn("已启用（0）");
  const { main, sub } = countIndicatorPanes(instances);
  return tWarn("已启用（{count}）· 主图 {main} / 副图 {sub}", {
    count: instances.length,
    main,
    sub,
  });
}

function sameParams(left: readonly number[], right: readonly number[]): boolean {
  return left.length === right.length && left.every((val, idx) => val === right[idx]);
}

function matchesIndicatorQuery(key: ChartIndicatorKey, query: string): boolean {
  const normalized = query.trim().toLowerCase();
  if (!normalized) return true;
  const config = INDICATOR_CONFIG[key];
  const label = (config.label ?? config.name).toLowerCase();
  if (label.includes(normalized) || key.toLowerCase().includes(normalized)) return true;
  return INDICATOR_SEARCH_LABELS[key].some(
    (alias) => alias.toLowerCase().includes(normalized) || tWarn(alias).toLowerCase().includes(normalized),
  );
}

type TriggerProps = {
  count: number;
  open: boolean;
  onToggle: () => void;
};

type MenuProps = {
  instances: ChartIndicatorInstance[];
  onCommit: (instances: ChartIndicatorInstance[]) => void;
  onDismiss: (reason: ChartPopoverDismissReason) => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
};

export const ChartIndicatorTrigger = forwardRef<HTMLButtonElement, TriggerProps>(function ChartIndicatorTrigger(
  { count, open, onToggle },
  ref,
) {
  return (
    <Button
      aria-expanded={open}
      aria-haspopup="dialog"
      data-testid="indicator-menu-trigger"
      onClick={onToggle}
      ref={ref}
      size="dense"
      trailingIcon={<ChevronDown aria-hidden="true" size={13} />}
      variant={open ? "solid" : "ghost"}
    >
      <span data-testid="indicator-menu-count">{tWarn("指标 {count}", { count })}</span>
    </Button>
  );
});

export function ChartIndicatorMenu({ instances, onCommit, onDismiss, triggerRef }: MenuProps) {
  const t = useT();
  const rootRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [paneCapNotice, setPaneCapNotice] = useState<string | null>(null);
  const activeTypes = new Set(instances.map((item) => item.type));
  const visibleSubPanes = countVisibleSubPanes(instances);

  useChartPopoverDismiss({ onDismiss, panelRef: rootRef, triggerRef });
  useEffect(() => rootRef.current?.focus(), []);

  const toggle = (type: ChartIndicatorKey) => {
    const alreadyActive = activeTypes.has(type);
    if (!alreadyActive && !INDICATOR_CONFIG[type].isStack && visibleSubPanes >= MAX_VISIBLE_SUB_PANES) {
      setPaneCapNotice(
        t("最多同时展开 {max} 个副图以保证主图高度；请先收起或暂隐其他副图指标。", {
          max: MAX_VISIBLE_SUB_PANES,
        }),
      );
      return;
    }
    setPaneCapNotice(null);
    const nextId =
      globalThis.crypto?.randomUUID?.() ?? `indicator-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    onCommit(toggleIndicatorType(instances, type, nextId));
  };

  const toggleVisibility = (instance: ChartIndicatorInstance) => {
    const currentlyVisible = instance.visible !== false;
    if (!currentlyVisible && indicatorPane(instance) === "sub" && visibleSubPanes >= MAX_VISIBLE_SUB_PANES) {
      setPaneCapNotice(
        t("最多同时展开 {max} 个副图以保证主图高度；请先收起或暂隐其他副图指标。", {
          max: MAX_VISIBLE_SUB_PANES,
        }),
      );
      return;
    }
    setPaneCapNotice(null);
    onCommit(
      instances.map((item) => {
        if (item.id !== instance.id) return item;
        if (currentlyVisible) return { ...item, visible: false };
        return {
          id: item.id,
          type: item.type,
          params: item.params,
          ...(item.paneHeight !== undefined ? { paneHeight: item.paneHeight } : {}),
        };
      }),
    );
  };

  return (
    <div
      aria-label={t("指标")}
      className="chart-panel__indicator-menu"
      data-chart-popover=""
      data-overlay-surface=""
      data-testid="indicator-menu"
      ref={rootRef}
      role="group"
      tabIndex={-1}
    >
      <section aria-label={t("指标目录")} className="chart-panel__indicator-menu-catalog">
        <TextInput
          aria-label={t("搜索指标")}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t("搜索指标或别名（如 ADX、BOLL）")}
          value={query}
        />
        {INDICATOR_GROUPS.map((group) => {
          const keys = (Object.keys(INDICATOR_CONFIG) as ChartIndicatorKey[]).filter(
            (key) => INDICATOR_CONFIG[key].group === group.id && matchesIndicatorQuery(key, query),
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
                        leadingIcon={active ? <Check aria-hidden="true" size={13} strokeWidth={2.2} /> : null}
                        onClick={() => toggle(key)}
                        size="dense"
                        trailingIcon={
                          <>
                            <span className="chart-panel__indicator-params">
                              {DEFAULT_INDICATOR_PARAMS[key].length
                                ? DEFAULT_INDICATOR_PARAMS[key].join(", ")
                                : t("无参数")}
                            </span>
                            <span className="chart-panel__indicator-pane">
                              {INDICATOR_CONFIG[key].isStack ? t("主图") : t("副图")}
                            </span>
                          </>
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
              (key) => INDICATOR_CONFIG[key].group === group.id && matchesIndicatorQuery(key, query),
            ),
        ) ? (
          <p className="chart-panel__indicator-empty">{t("没有匹配的指标")}</p>
        ) : null}
      </section>
      <section aria-label={t("已启用指标")} className="chart-panel__indicator-menu-settings">
        <h4 className="chart-panel__indicator-group-title">{enabledHeading(instances)}</h4>
        {paneCapNotice ? (
          <p className="chart-panel__indicator-notice" role="status">
            {paneCapNotice}
          </p>
        ) : null}
        {instances.length === 0 ? (
          <p className="chart-panel__indicator-empty">{t("尚未启用任何指标。从左边点一个。")}</p>
        ) : (
          <ul className="chart-panel__indicator-enabled">
            {instances.map((instance) => {
              const visible = instance.visible !== false;
              const defaultParams = DEFAULT_INDICATOR_PARAMS[instance.type];
              const isModified = !sameParams(instance.params, defaultParams);
              const name = instanceShortName(instance);
              return (
                <li key={instance.id} className="chart-panel__indicator-instance">
                  <div className="chart-panel__indicator-instance-head">
                    <span className="chart-panel__indicator-instance-name" title={name}>
                      {name}
                    </span>
                    <div className="chart-panel__indicator-instance-tools">
                      <button
                        type="button"
                        aria-label={visible ? t("暂隐指标 {name}", { name }) : t("显示指标 {name}", { name })}
                        aria-pressed={!visible}
                        title={visible ? t("暂时隐藏线条（保留自定义参数）") : t("恢复显示指标")}
                        onClick={() => toggleVisibility(instance)}
                      >
                        {visible ? <Eye aria-hidden="true" size={14} /> : <EyeOff aria-hidden="true" size={14} />}
                      </button>
                      {isModified ? (
                        <button
                          type="button"
                          aria-label={t("恢复默认参数 {name}", { name })}
                          title={t("恢复默认参数")}
                          onClick={() =>
                            onCommit(
                              instances.map((item) =>
                                item.id === instance.id ? { ...item, params: [...defaultParams] } : item,
                              ),
                            )
                          }
                        >
                          <RotateCcw aria-hidden="true" size={13} />
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <div className="chart-panel__indicator-instance-params">
                    <IndicatorParamsInput
                      params={instance.params}
                      type={instance.type}
                      onCommit={(params) =>
                        onCommit(instances.map((item) => (item.id === instance.id ? { ...item, params } : item)))
                      }
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <p className="chart-panel__indicator-footnote">
          {t("图表指标仅作用于画布看盘，与右侧「分析」的指标方案相互独立；可在「自定义方案」中一键导入当前可见指标。")}
        </p>
      </section>
    </div>
  );
}
