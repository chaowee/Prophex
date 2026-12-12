import { useEffect, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import { DEFAULT_INDICATOR_PARAMS, INDICATOR_CONFIG } from "./chart-panel-runtime";
import { MAX_INDICATOR_PARAM, type ChartIndicatorKey } from "./chart-types";
import { INDICATOR_PARAM_SPECS, validateIndicatorParams } from "./indicator-param-schema";

/**
 * 指标参数输入的唯一实现：画布菜单与分析「自定义方案」共用。
 *
 * 空参数是否合法由目录的 `minCount` 决定，不在调用方写指标名特例。
 */
export function IndicatorParamsInput({
  type,
  params,
  disabled = false,
  onCommit,
}: {
  type: ChartIndicatorKey;
  params: number[];
  disabled?: boolean;
  onCommit: (params: number[]) => void;
}) {
  const t = useT();
  const textValue = params.join(", ");
  const [text, setText] = useState(textValue);
  const [rejectedReason, setRejectedReason] = useState<string | null>(null);
  const spec = INDICATOR_PARAM_SPECS[type];
  const config = INDICATOR_CONFIG[type];
  const name = config.label ?? config.name;

  useEffect(() => {
    setText(textValue);
    setRejectedReason(null);
  }, [textValue, type]);

  const reject = (reason: string) => {
    setText(textValue);
    setRejectedReason(reason);
  };

  const commit = () => {
    const parts = text
      .split(",")
      .map((part) => part.trim())
      .filter((part) => part.length > 0);
    if (parts.length === 0 && spec.minCount > 0) {
      reject(t("参数不能为空，已恢复原值。"));
      return;
    }
    const numbers = parts.map(Number);
    const check = validateIndicatorParams(type, numbers);
    if (!check.ok) {
      if (check.reason === "wrong_count") {
        const { minCount, maxCount } = check.expectedCount;
        reject(
          minCount === maxCount
            ? t("参数无效：该指标需要 {count} 个参数。", { count: minCount })
            : t("参数无效：该指标支持 {min}–{max} 个参数。", { min: minCount, max: maxCount }),
        );
      } else if (check.reason === "non_integer_period") {
        reject(t("参数无效：周期参数必须为正整数（1–{max}）。", { max: MAX_INDICATOR_PARAM }));
      } else {
        reject(t("参数无效：每个数值需是 1–{max} 之间的有效数。", { max: MAX_INDICATOR_PARAM }));
      }
      return;
    }
    setRejectedReason(null);
    onCommit(check.params);
  };

  if (DEFAULT_INDICATOR_PARAMS[type].length === 0 && params.length === 0) {
    return <span className="type-label-sm">{t("无参数")}</span>;
  }

  return (
    <>
      <TextInput
        aria-label={t("{name} 参数（逗号分隔）", { name })}
        disabled={disabled}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            commit();
          }
        }}
      />
      {rejectedReason ? (
        <p className="chart-panel__indicator-error" role="alert">
          {rejectedReason}
        </p>
      ) : null}
    </>
  );
}
