import type { ReactNode } from "react";

import { DIGEST_UNCOVERED_SENTINEL, type OutputLanguage } from "@/generated/gateway-contracts";
import { useT } from "@/ui/lib/i18n/ui-language";

import type { ReportDigestSections } from "@/generated/gateway-response-contracts";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";

/**
 * 买方四章因果备忘录：按"盘面结构 → 资金与仓位 → 多空交锋与终审取舍 → 执行剧本与失效风控"
 * 在单张连续研报底纸内展开，仅用细线分章，消除碎片化外框。
 */
const DIGEST_CHAPTERS: Array<{
  id: "market_structure" | "flow_and_positioning" | "ic_verdict" | "execution_and_risk" | "history";
  index?: string;
  title: string;
  keys: Array<keyof ReportDigestSections>;
}> = [
  { id: "market_structure", index: "01", title: "盘面结构与筹码地形", keys: ["market_structure"] },
  { id: "flow_and_positioning", index: "02", title: "资金流与衍生品仓位", keys: ["flow_and_positioning"] },
  { id: "ic_verdict", index: "03", title: "多空交锋与终审取舍", keys: ["ic_verdict"] },
  { id: "execution_and_risk", index: "04", title: "执行剧本与失效风控", keys: ["execution_and_risk"] },
  { id: "history", index: "05", title: "历史对比", keys: ["historical_comparison_summary"] },
];

function digestPoints(
  value: string[] | string | null | undefined,
  t: ReturnType<typeof useT>,
): Array<{ text: string; uncovered: boolean }> {
  const lines = (Array.isArray(value) ? value : [value])
    .map((line) => (typeof line === "string" ? line.trim() : ""))
    .filter(Boolean);
  return lines.map((text) =>
    text.toLowerCase() === DIGEST_UNCOVERED_SENTINEL
      ? { text: t("本节上游未覆盖。"), uncovered: true }
      : { text, uncovered: false },
  );
}

export function ReportNarrative({
  digest,
  comparisonFallback,
  contentLanguage,
  background,
  dataGapExtra,
  hasReference = false,
  history,
}: {
  digest: ReportDigestSections | null | undefined;
  comparisonFallback?: string | null;
  contentLanguage?: OutputLanguage;
  background?: ReactNode;
  dataGapExtra?: ReactNode;
  hasReference?: boolean;
  history?: ReactNode;
}) {
  const t = useT();
  const chapters = DIGEST_CHAPTERS.map((chapter) => {
    if (chapter.id === "history" && !hasReference) {
      return {
        id: chapter.id,
        index: chapter.index,
        title: t(chapter.title),
        points: [],
      };
    }
    const fromDigest = digest ? chapter.keys.flatMap((key) => digestPoints(digest[key], t)) : [];
    const points =
      chapter.id === "history" && fromDigest.length === 0 && comparisonFallback
        ? digestPoints(comparisonFallback, t)
        : fromDigest;
    return {
      id: chapter.id,
      index: chapter.index,
      title: t(chapter.title),
      points,
    };
  }).filter(
    (chapter) =>
      (chapter.id !== "history" || hasReference) &&
      (chapter.points.length > 0 ||
        (chapter.id === "flow_and_positioning" && Boolean(background)) ||
        (chapter.id === "execution_and_risk" && Boolean(dataGapExtra)) ||
        (chapter.id === "history" && Boolean(history))),
  );

  if (chapters.length === 0) return null;

  return (
    <div className="report-narrative" data-testid="report-narrative">
      {chapters.map((chapter) => (
        <section key={chapter.id} className="report-narrative__chapter" aria-label={chapter.title}>
          <div className="report-narrative__chapter-head">
            {chapter.index ? <span className="report-narrative__chapter-index">{chapter.index}</span> : null}
            <h3>{chapter.title}</h3>
          </div>
          {chapter.points.length > 0 ? (
            <ul className="report-narrative__points">
              {chapter.points.map((point, idx) => (
                <li
                  key={`${chapter.id}-${idx}`}
                  className={point.uncovered ? "report-narrative__uncovered" : undefined}
                  lang={point.uncovered ? undefined : contentLanguage}
                >
                  {point.uncovered ? point.text : <EmphasisText text={point.text} />}
                </li>
              ))}
            </ul>
          ) : null}
          {chapter.id === "flow_and_positioning" && background ? background : null}
          {chapter.id === "execution_and_risk" && dataGapExtra ? (
            <div className="report-narrative__footnote">{dataGapExtra}</div>
          ) : null}
          {chapter.id === "history" && history ? history : null}
        </section>
      ))}
    </div>
  );
}
