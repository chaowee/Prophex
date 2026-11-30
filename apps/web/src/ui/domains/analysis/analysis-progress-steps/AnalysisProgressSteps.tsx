import { useT } from "@/ui/lib/i18n/ui-language";
import type { AnalysisProgressStep } from "./analysis-progress-steps-model";

export function AnalysisProgressSteps({ steps }: { steps: AnalysisProgressStep[] }) {
  const t = useT();
  if (steps.length === 0) {
    return null;
  }
  return (
    <div className="analysis-progress-steps" role="list" aria-label={t("分析阶段")}>
      {steps.map((step) => (
        <span
          key={step.id}
          role="listitem"
          aria-current={step.state === "active" ? "step" : undefined}
          data-state={step.state}
          className={`analysis-progress-step is-${step.state}`}
        >
          {step.label}
          {/* degraded 不该只在颜色上表达：读屏用户看不到"变暗/变黄"。外挂一段
              屏外文本，让列表项的可访问名带上降级结论（随行读出，无需拿 aria-live 反复播报）。 */}
          {step.state === "degraded" ? <span className="sr-only">{t("（结果降级）")}</span> : null}
        </span>
      ))}
    </div>
  );
}
