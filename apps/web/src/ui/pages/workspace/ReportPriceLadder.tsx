import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";

import type { PriceLadderItemResponse } from "@/generated/gateway-response-contracts";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { formatPriceLadderRole } from "./report-quality-labels";
import { formatPriceLadderHint } from "./report-structure-labels";

function formatSignedPct(value: number | null | undefined): string | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}

function nodeToneClass(roles: PriceLadderItemResponse["roles"]): string {
  if (roles.includes("invalidation") || roles.includes("plan_stop")) {
    return "report-price-ladder__node report-price-ladder__node--danger";
  }
  if (roles.includes("plan_tp1") || roles.includes("plan_tp2") || roles.includes("plan_runner")) {
    return "report-price-ladder__node report-price-ladder__node--target";
  }
  if (roles.includes("plan_entry") || roles.includes("observation_zone")) {
    return "report-price-ladder__node report-price-ladder__node--entry";
  }
  return "report-price-ladder__node";
}

function roleToneClass(roles: PriceLadderItemResponse["roles"]): string {
  if (roles.includes("invalidation") || roles.includes("plan_stop")) return "report-price-ladder__tag--danger";
  if (roles.includes("plan_tp1") || roles.includes("plan_tp2") || roles.includes("plan_runner")) {
    return "report-price-ladder__tag--target";
  }
  if (roles.includes("plan_entry") || roles.includes("observation_zone")) return "report-price-ladder__tag--entry";
  return "";
}

/**
 * 空间价位尺：按价格从高到低沿连续纵轴排列阻力、目标、当前价基准游标、承接与失效位。
 *
 * 同一价格容差内重合的多重身份合并为同行标签簇，看盘时一眼对准当前价上下的盈亏空间与筹码摩擦墙。
 */
export function ReportPriceLadder({ ladder }: { ladder: PriceLadderItemResponse[] | undefined }) {
  const t = useT();
  const language = useUiLanguage();
  if (!ladder?.length) return null;

  return (
    <div className="report-price-ladder" data-testid="report-price-ladder">
      <ul className="report-price-ladder__list" aria-label={t("空间价位尺")}>
        {ladder.map((item, index) => {
          const isAnchor = item.roles.includes("live_price");
          const priceDisplay = item.range_text ? formatReportRange(item.range_text) : formatReportNumber(item.price);
          const distance = isAnchor ? null : formatSignedPct(item.distance_pct);
          const nonAnchorRoles = item.roles.filter((role) => role !== "live_price");
          const formattedHint = formatPriceLadderHint(item.label_hint, language);

          if (isAnchor) {
            return (
              <li
                key={`anchor-${item.price}-${index}`}
                className="report-price-ladder__row--anchor"
                data-testid="report-price-ladder-anchor"
              >
                <div className="report-price-ladder__anchor-main">
                  <span className="report-price-ladder__anchor-line" aria-hidden="true" />
                  <span className="report-price-ladder__anchor-badge">{t("当前价")}</span>
                  <strong className="report-price-ladder__anchor-price">{priceDisplay}</strong>
                  <span className="report-price-ladder__anchor-line" aria-hidden="true" />
                </div>
                {nonAnchorRoles.length > 0 ? (
                  <div className="report-price-ladder__anchor-tags">
                    {nonAnchorRoles.map((role) => {
                      const tone = roleToneClass([role]);
                      return (
                        <span
                          key={role}
                          className={tone ? `report-price-ladder__tag ${tone}` : "report-price-ladder__tag"}
                        >
                          {formatPriceLadderRole(role, language)}
                        </span>
                      );
                    })}
                  </div>
                ) : null}
              </li>
            );
          }

          return (
            <li key={`${item.price}-${index}`} className="report-price-ladder__row">
              <span aria-hidden="true" className={nodeToneClass(item.roles)} />
              <div className="report-price-ladder__price-col">
                <span className="report-price-ladder__price">{priceDisplay}</span>
                {distance ? <span className="report-price-ladder__distance">{distance}</span> : null}
              </div>
              <div className="report-price-ladder__tags">
                {item.roles.map((role) => {
                  const tone = roleToneClass([role]);
                  return (
                    <span key={role} className={tone ? `report-price-ladder__tag ${tone}` : "report-price-ladder__tag"}>
                      {formatPriceLadderRole(role, language)}
                    </span>
                  );
                })}
                {formattedHint ? <span className="report-price-ladder__hint">{formattedHint}</span> : null}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
