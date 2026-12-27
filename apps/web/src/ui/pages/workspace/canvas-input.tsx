import { joinList, translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { formatPersonaLabel } from "@/ui/lib/presentation";
import { CHART_TOOL_LABELS } from "@/ui/domains/workspace/chart-panel/chart-labels";

import type { ReportCanvasEvidenceEntry } from "@/generated/gateway-response-contracts";
import {
  CANVAS_CITATION_VIA_LABELS,
  CANVAS_READOUT_STATUS_LABELS,
  formatCanvasReadoutReason,
} from "./report-provenance-labels";

function citationsText(entry: ReportCanvasEvidenceEntry, t: ReturnType<typeof useT>, language: OutputLanguage): string {
  if (!entry.citations.length) return t("未被角色引用");
  return joinList(
    language,
    entry.citations.map((citation) => {
      const via = citation.via.map((item) => translate(CANVAS_CITATION_VIA_LABELS[item] ?? item, language)).join("/");
      return t("{persona}（{via}）", {
        persona: formatPersonaLabel(citation.persona, language),
        via,
      });
    }),
  );
}

function readoutStatusText(entry: ReportCanvasEvidenceEntry, language: OutputLanguage): string {
  if (entry.readout === "none") return translate("无几何读数", language);
  return translate(CANVAS_READOUT_STATUS_LABELS[entry.readout_status ?? ""] ?? "未记录", language);
}

/** 数据明细「画布输入」的一行：kind、锚点、读数一句话、引用者、备注。 */
export function CanvasInputRows({
  entries,
  contentLanguage,
}: {
  entries: ReportCanvasEvidenceEntry[];
  contentLanguage?: OutputLanguage;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <ul className="canvas-input__list">
      {entries.map((entry) => {
        const kind = t((CHART_TOOL_LABELS as Record<string, string>)[entry.kind] ?? entry.kind);
        const status = readoutStatusText(entry, language);
        const reason = formatCanvasReadoutReason(entry.unavailable_reason, language);
        const reading = entry.readout_summary || (reason ? t("{status}（{reason}）", { status, reason }) : status);
        return (
          <li key={entry.asset_id} className="canvas-input__row">
            <div className="canvas-input__head">
              <span className="canvas-input__kind">{kind}</span>
              {typeof entry.anchor_count === "number" && entry.anchor_count > 0 ? (
                <span className="canvas-input__meta">
                  {t(
                    "{count} 个锚点",
                    { count: entry.anchor_count },
                    entry.anchor_count === 1 ? "report.anchors.one" : undefined,
                  )}
                </span>
              ) : null}
              {entry.projected ? <span className="canvas-input__tag">{t("投影")}</span> : null}
              {entry.time_span_collapsed ? <span className="canvas-input__tag">{t("同 bar 时间空间")}</span> : null}
            </div>
            <p className="canvas-input__reading" lang={entry.readout_summary ? contentLanguage : undefined}>
              {reading}
            </p>
            {entry.note ? <p className="canvas-input__note">{t("备注：{note}", { note: entry.note })}</p> : null}
            <p className="canvas-input__citations">{citationsText(entry, t, language)}</p>
          </li>
        );
      })}
    </ul>
  );
}
