import { useEffect, useRef, useState } from "react";

import type { ReportUserDecisionStatus } from "@/generated/gateway-contracts";
import type { ReportUserDecisionResponse } from "@/generated/gateway-response-contracts";
import { formatErrorFact, gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { TextInput } from "@/ui/primitives/text-input";

import { deleteReportDecision, upsertReportDecision } from "@/ui/domains/report/report-client";

const DECISION_OPTIONS: ReadonlyArray<{ status: ReportUserDecisionStatus; label: string }> = [
  { status: "adopted", label: "采纳执行" },
  { status: "adjusted", label: "调整后执行" },
  { status: "skipped", label: "放弃观望" },
];

export function ReportDecisionStamp({
  reportId,
  initialDecision,
  onUpdated,
}: {
  reportId: string;
  initialDecision?: ReportUserDecisionResponse | null;
  onUpdated?: (decision: ReportUserDecisionResponse | null) => void;
}) {
  const t = useT();
  const [decision, setDecision] = useState<ReportUserDecisionResponse | null>(initialDecision ?? null);
  const [note, setNote] = useState(initialDecision?.note ?? "");
  const [saving, setSaving] = useState(false);
  const [errorFact, setErrorFact] = useState<ErrorFact | null>(null);
  const mountedRef = useRef(true);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    requestSeqRef.current += 1;
    setDecision(initialDecision ?? null);
    setNote(initialDecision?.note ?? "");
    setSaving(false);
    setErrorFact(null);
  }, [reportId, initialDecision]);

  const handleSelect = async (status: ReportUserDecisionStatus) => {
    const seq = ++requestSeqRef.current;
    setSaving(true);
    setErrorFact(null);
    try {
      if (decision?.status === status) {
        await deleteReportDecision(reportId);
        if (!mountedRef.current || requestSeqRef.current !== seq) return;
        setDecision(null);
        setNote("");
        onUpdated?.(null);
      } else {
        const saved = await upsertReportDecision(reportId, {
          status,
          note: note.trim() || null,
        });
        if (!mountedRef.current || requestSeqRef.current !== seq) return;
        setDecision(saved);
        onUpdated?.(saved);
      }
    } catch (error) {
      if (mountedRef.current && requestSeqRef.current === seq) {
        setErrorFact(gatewayErrorFact(error, "保存个人决定"));
      }
    } finally {
      if (mountedRef.current && requestSeqRef.current === seq) {
        setSaving(false);
      }
    }
  };

  const handleSaveNote = async () => {
    if (!decision) return;
    const seq = ++requestSeqRef.current;
    setSaving(true);
    setErrorFact(null);
    try {
      const saved = await upsertReportDecision(reportId, {
        status: decision.status,
        note: note.trim() || null,
      });
      if (!mountedRef.current || requestSeqRef.current !== seq) return;
      setDecision(saved);
      onUpdated?.(saved);
    } catch (error) {
      if (mountedRef.current && requestSeqRef.current === seq) {
        setErrorFact(gatewayErrorFact(error, "保存备注"));
      }
    } finally {
      if (mountedRef.current && requestSeqRef.current === seq) {
        setSaving(false);
      }
    }
  };

  return (
    <section className="report-decision-stamp" data-testid="report-decision-stamp" aria-label={t("个人执行决定印章")}>
      <div className="report-decision-stamp__row">
        <span className="report-decision-stamp__label">{t("个人决定（可选）")}</span>
        <div className="report-decision-stamp__choices" role="group" aria-label={t("决定状态")}>
          {DECISION_OPTIONS.map((opt) => (
            <Button
              key={opt.status}
              size="dense"
              variant={decision?.status === opt.status ? "solid" : "quiet"}
              aria-pressed={decision?.status === opt.status}
              disabled={saving}
              onClick={() => void handleSelect(opt.status)}
            >
              {t(opt.label)}
            </Button>
          ))}
        </div>
      </div>
      {decision ? (
        <div className="report-decision-stamp__note-row">
          <TextInput
            size="dense"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder={t("补充一句实际执行或放弃原因，供日后研究复盘统计…")}
            aria-label={t("决定备注")}
          />
          <Button size="dense" variant="quiet" disabled={saving} onClick={() => void handleSaveNote()}>
            {t("保存备注")}
          </Button>
        </div>
      ) : null}
      {errorFact ? (
        <p className="report-decision-stamp__error" role="alert">
          {formatErrorFact(errorFact)}
        </p>
      ) : null}
    </section>
  );
}
