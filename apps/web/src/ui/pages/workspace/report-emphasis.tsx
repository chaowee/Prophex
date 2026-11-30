import { useMemo, type ReactNode } from "react";

import { parseEmphasis } from "./report-emphasis-parse";

/** 类名显式写出（不搞插值拼接）——样式门禁按"类名 ↔ 引用"对账，两边都要能逐字看到。 */
function classNameFor(kind: "strong" | "bull" | "bear" | "warn"): string {
  if (kind === "bull") {
    return "report-emphasis__bull";
  }
  if (kind === "bear") {
    return "report-emphasis__bear";
  }
  if (kind === "warn") {
    return "report-emphasis__warn";
  }
  return "report-emphasis__strong";
}

/** 有标记才值得拆节点——纯文本段直接原样返回，DOM 与从前一致。 */
export function EmphasisText({ text }: { text: string }): ReactNode {
  const segments = useMemo(() => parseEmphasis(text), [text]);
  const first = segments[0];
  if (segments.length === 1 && first && first.kind === "plain") {
    return first.text;
  }
  return segments.map((segment, index) =>
    segment.kind === "plain" ? (
      segment.text
    ) : (
      <strong key={index} className={classNameFor(segment.kind)}>
        {segment.text}
      </strong>
    ),
  );
}
