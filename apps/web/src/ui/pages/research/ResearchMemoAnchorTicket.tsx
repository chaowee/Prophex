import { useEffect, useMemo, useState } from "react";
import { Bell, Check } from "lucide-react";

import { createPriceAlert, usePriceAlerts } from "@/ui/lib/alerts-client";
import { formatErrorFact, gatewayErrorFact, keyFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { Button } from "@/ui/primitives/button";
import { TextInput } from "@/ui/primitives/text-input";

import { GUARDRAIL_STATUS_LABELS, STRATEGIC_ZONE_ROLE_LABELS, strategicZoneTone } from "./research-labels";
import type { ResearchDocument } from "@/generated/gateway-response-contracts";

type StrategicAnchor = NonNullable<ResearchDocument["anchor"]>;

function normalizeComparablePrice(raw: string): string | null {
  const cleaned = raw.replace(/,/g, "").trim();
  if (!cleaned) return null;
  const num = Number(cleaned);
  if (!Number.isFinite(num) || num <= 0) return null;
  if (/^\d+(?:\.\d+)?$/.test(cleaned)) {
    const [intPart = "0", fracPart = ""] = cleaned.split(".");
    const normInt = intPart.replace(/^0+(?=\d)/, "");
    const normFrac = fracPart.replace(/0+$/, "");
    return normFrac ? `${normInt}.${normFrac}` : normInt;
  }
  return String(num);
}

interface ResearchMemoAnchorTicketProps {
  anchor: StrategicAnchor;
  docSymbol: string | null;
  updatingAnchor: boolean;
  onToggleAnchor: (
    anchorId: string,
    nextActive: boolean,
    patch?: { title?: string; invalidation_price?: string | null },
  ) => void;
  onInspectSymbol?: (symbol: string) => void;
}

export function ResearchMemoAnchorTicket({
  anchor,
  docSymbol,
  updatingAnchor,
  onToggleAnchor,
  onInspectSymbol,
}: ResearchMemoAnchorTicketProps) {
  const t = useT();
  const notify = useOptionalNotify();
  const priceAlerts = usePriceAlerts();
  const [invDraft, setInvDraft] = useState(anchor.invalidation_price ?? "");
  const [alertStatus, setAlertStatus] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [bindingAlert, setBindingAlert] = useState(false);

  useEffect(() => {
    setInvDraft(anchor.invalidation_price ?? "");
    setAlertStatus(null);
  }, [anchor.anchor_id, anchor.invalidation_price]);

  const invDraftDirty = invDraft.trim() !== (anchor.invalidation_price ?? "").trim();
  const alertTargetSymbol = anchor.symbol ?? docSymbol ?? "BTCUSDT";
  const trimmedInv = invDraft.trim();
  const normalizedInv = normalizeComparablePrice(trimmedInv);
  const alreadyArmed = useMemo(
    () =>
      Boolean(
        normalizedInv &&
        priceAlerts.some(
          (item) =>
            item.symbol === alertTargetSymbol &&
            item.status === "armed" &&
            normalizeComparablePrice(item.price_low) === normalizedInv,
        ),
      ),
    [alertTargetSymbol, normalizedInv, priceAlerts],
  );

  const handleBindInvalidationAlert = async () => {
    if (!trimmedInv || alreadyArmed) return;
    setBindingAlert(true);
    setAlertStatus(null);
    const suffix = ` (${t("战略证伪位")})`;
    const maxTitleChars = Math.max(1, 120 - suffix.length);
    const boundedTitle = anchor.title.length > maxTitleChars ? anchor.title.slice(0, maxTitleChars) : anchor.title;
    try {
      await createPriceAlert({
        symbol: alertTargetSymbol,
        source_kind: "manual",
        condition: anchor.invalidation_direction === "above" ? "cross_up" : "cross_down",
        trigger_mode: "close",
        timeframe: "4h",
        price_low: trimmedInv,
        label: `${boundedTitle}${suffix}`,
      });
      const okMsg = t("已为 {symbol} 证伪位 {price} 创建本地触价提醒。", {
        symbol: alertTargetSymbol,
        price: trimmedInv,
      });
      setAlertStatus({ tone: "ok", text: okMsg });
      notify?.success(keyFact("已为战略证伪位创建本地触价提醒。"), { key: "research-anchor-alert", scope: "research" });
    } catch (error: unknown) {
      const fact = gatewayErrorFact(error, "触价提醒");
      setAlertStatus({ tone: "error", text: formatErrorFact(fact) });
      notify?.error(fact, { key: "research-anchor-alert", scope: "research" });
    } finally {
      setBindingAlert(false);
    }
  };

  return (
    <section className="research-memo__hero-ticket" data-testid="strategic-anchor-card" aria-label={t("战略基线票据")}>
      <div className="research-anchor-ticket__head">
        <h2>{t("战略基线票据")}</h2>
        <span className="report-page__ruling-stamp research-anchor-ticket__status">
          <span className={`research-dot research-dot--${anchor.is_active ? "bull" : "neutral"}`} aria-hidden="true" />
          <span>{t(GUARDRAIL_STATUS_LABELS[anchor.is_active ? "active" : anchor.guardrail_status])}</span>
        </span>
      </div>

      <h3 className="research-anchor-ticket__title">{anchor.title}</h3>
      <p className="research-anchor-ticket__thesis">
        <EmphasisText text={anchor.thesis} />
      </p>

      {anchor.key_zones.length > 0 ? (
        <div className="research-anchor-zones" aria-label={t("战略区划价格带")}>
          <span className="research-ticket-ledger__label">{t("战略区划价格带")}</span>
          <ul className="research-zone-list">
            {anchor.key_zones.slice(0, 5).map((zone, zIdx) => {
              const zTone = strategicZoneTone(zone.role);
              return (
                <li key={`${zone.role}-${zIdx}`} className="research-zone-list__row">
                  <div className="research-zone-list__head">
                    <span className="research-zone-list__role">
                      <span className={`research-dot research-dot--${zTone}`} aria-hidden="true" />
                      <span>{t(STRATEGIC_ZONE_ROLE_LABELS[zone.role])}</span>
                    </span>
                    <span className="research-zone-list__range">
                      {formatReportRange(`${zone.price_low} - ${zone.price_high}`)}
                    </span>
                  </div>
                  <span className="research-zone-list__label">{zone.label}</span>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      <div className="research-ticket-ledger">
        <div className="research-ticket-ledger__cell">
          <label className="research-ticket-ledger__label" htmlFor={`anchor-inv-${anchor.anchor_id}`}>
            {t("战略证伪价")}
          </label>
          <TextInput
            id={`anchor-inv-${anchor.anchor_id}`}
            size="dense"
            inputMode="decimal"
            className="type-data-md research-ticket-ledger__screen-only"
            value={invDraft}
            onChange={(event) => setInvDraft(event.target.value)}
            placeholder={t("输入触发失效的价格")}
          />
          <span className="research-ticket-ledger__value research-ticket-ledger__print-only">
            {trimmedInv ? formatReportNumber(trimmedInv) : "--"}
          </span>
        </div>
        <div className="research-ticket-ledger__cell">
          <span className="research-ticket-ledger__label">{t("本地触价守护")}</span>
          <Button
            size="dense"
            variant="quiet"
            className="research-ticket-ledger__alert-btn"
            leadingIcon={alreadyArmed ? <Check size={13} aria-hidden="true" /> : <Bell size={13} aria-hidden="true" />}
            disabled={bindingAlert || !trimmedInv || alreadyArmed}
            onClick={() => void handleBindInvalidationAlert()}
          >
            {bindingAlert
              ? t("创建中…")
              : alreadyArmed
                ? t("已设防 {symbol}", { symbol: alertTargetSymbol })
                : t("绑定 {symbol} 提醒", { symbol: alertTargetSymbol })}
          </Button>
          <span className="research-ticket-ledger__value research-ticket-ledger__print-only">
            {t("{symbol}（应用内设防）", { symbol: alertTargetSymbol })}
          </span>
        </div>
      </div>

      {anchor.invalidation_macro_rule ? (
        <p className="research-anchor-ticket__rule">
          {t("宏观自动失效红线：{rule}", { rule: anchor.invalidation_macro_rule })}
        </p>
      ) : null}
      {anchor.upcoming_risk_events.length > 0 ? (
        <div className="research-anchor-events">
          <span className="research-ticket-ledger__label">{t("前方风险事件")}</span>
          <ul>
            {anchor.upcoming_risk_events.slice(0, 4).map((ev) => (
              <li key={ev}>{ev}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {anchor.guardrail_reason ? <p className="research-anchor-ticket__rule">{anchor.guardrail_reason}</p> : null}
      {alertStatus ? (
        <p
          className={alertStatus.tone === "error" ? "report-decision-stamp__error" : "research-anchor-ticket__rule"}
          role={alertStatus.tone === "error" ? "alert" : "status"}
        >
          {alertStatus.text}
        </p>
      ) : null}

      <div className="research-anchor-ticket__actions">
        {onInspectSymbol ? (
          <Button size="dense" variant="quiet" onClick={() => onInspectSymbol(alertTargetSymbol)}>
            {t("回图表查看")}
          </Button>
        ) : null}
        {anchor.is_active && invDraftDirty ? (
          <Button
            size="dense"
            variant="solid"
            disabled={updatingAnchor}
            onClick={() =>
              onToggleAnchor(anchor.anchor_id, true, {
                invalidation_price: invDraft.trim() || null,
              })
            }
          >
            {t("保存证伪价")}
          </Button>
        ) : null}
        <Button
          size="dense"
          variant={anchor.is_active ? "quiet" : "solid"}
          disabled={updatingAnchor}
          onClick={() =>
            onToggleAnchor(anchor.anchor_id, !anchor.is_active, {
              invalidation_price: invDraft.trim() || null,
            })
          }
        >
          {anchor.is_active ? t("停用战略基线") : t("设为生效战略基线")}
        </Button>
      </div>
    </section>
  );
}
