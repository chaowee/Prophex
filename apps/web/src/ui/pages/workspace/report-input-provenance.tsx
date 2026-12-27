import { joinList, translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import {
  formatSignalDirectionLabel,
  formatStageLabel,
  formatTimeframeLabel,
  formatTimestampOrDash,
} from "@/ui/lib/presentation";
import { formatAnalysisPresetLabel } from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import { CanvasInputRows } from "./canvas-input";
import { groupTechnicalInputs, TECHNICAL_INPUT_ITEMS, technicalInputAudienceCounts } from "./constants";
import { formatReportNumber } from "@/ui/domains/report/report-numbers";
import { DEGRADATION_REASON_LABELS } from "./report-provenance-labels";
import { formatIssueLocation } from "./report-quality-labels";
import { MARKET_DATA_SOURCE_LABELS } from "./workspace-labels";
import type { ReportBackgroundProvenance, ReportDegradation } from "@/generated/gateway-response-contracts";
import type { ReportInputProvenance } from "@/generated/gateway-response-contracts";

const ROLE_LABELS: Record<string, string> = {
  analysis_main: "主",
  analysis_reference: "参考",
  asset_timeframe: "资产档",
};

/** 历史已存报告的旧技术块键名兼容显示表，避免旧快照落入英文原键。 */
const LEGACY_INPUT_KEY_LABELS: Record<string, string> = {
  trend_context: "趋势与位置",
  momentum_context: "动量与背离",
  volatility_context: "波动与区间",
  structure_context: "支撑阻力",
  bollinger: "布林带",
  ichimoku: "一目均衡表",
  cci: "CCI",
  kdj: "KDJ",
  obv: "OBV 量价确认",
  vegas_context: "维加斯通道",
};

/** 报告背景只给 live / cached 出界面名；其余来源照原样念（与改造前一致）。 */
function sourceLabel(source: string, language: OutputLanguage): string {
  return translate(source === "live" || source === "cached" ? MARKET_DATA_SOURCE_LABELS[source] : source, language);
}

function timeframe(value: string | null | undefined, language: OutputLanguage): string {
  return value ? formatTimeframeLabel(value, language) : translate("未记录", language);
}

/**
 * 目标周期：这一次 TP2 读的那一档。1w 没有更高档是设计，不是没记录；
 * 旧报告的溯源里没有这一格——那才叫"未记录"。
 */
function objectiveText(provenance: ReportInputProvenance, language: OutputLanguage): string {
  if (provenance.objective_timeframe) return timeframe(provenance.objective_timeframe, language);
  return translate(provenance.primary_timeframe === "1w" ? "无（已是最高档）" : "未记录", language);
}

function backgroundRow(background: ReportBackgroundProvenance, language: OutputLanguage) {
  return {
    timeframe: timeframe(background.timeframe, language),
    roles:
      background.roles.map((role) => translate(ROLE_LABELS[role] ?? role, language)).join(" / ") ||
      translate("背景", language),
    asOf: formatTimestampOrDash(background.as_of),
    source: sourceLabel(background.data_source, language),
  };
}

function singleReasonTokenText(token: string, language: OutputLanguage): string {
  const exact = DEGRADATION_REASON_LABELS[token];
  if (exact) {
    return translate(exact, language);
  }
  const colonIndex = token.indexOf(":");
  if (colonIndex > 0) {
    const code = token.slice(0, colonIndex).trim();
    const rawLocation = token.slice(colonIndex + 1).trim();
    const codeLabel = DEGRADATION_REASON_LABELS[code];
    if (codeLabel && rawLocation) {
      const locationLabel = formatIssueLocation(rawLocation, language) ?? rawLocation;
      return translate("{status}（{reason}）", language, {
        status: translate(codeLabel, language),
        reason: locationLabel,
      });
    }
  }
  return translate("原因码 {reason}", language, { reason: token });
}

function reasonText(item: ReportDegradation, language: OutputLanguage): string {
  const reason = item.reason;
  if (reason === "market_derivatives_partial") {
    const label = translate(DEGRADATION_REASON_LABELS[reason] ?? reason, language);
    const singleMissing = item.missing_sources === 1;
    const explicitKey = item.wait_ms
      ? singleMissing
        ? "report.missing_sources_wait.one"
        : undefined
      : singleMissing
        ? "report.missing_sources.one"
        : undefined;
    return translate(
      item.wait_ms ? "{label}（{missing} 个来源缺失，等待约 {seconds}s）" : "{label}（{missing} 个来源缺失）",
      language,
      {
        label,
        missing: item.missing_sources,
        seconds: item.wait_ms ? Math.round(item.wait_ms / 1000) : 0,
      },
      explicitKey,
    );
  }
  if (reason === "asset_timeframe_unavailable") {
    return `${timeframe(item.timeframe, language)} ${translate(DEGRADATION_REASON_LABELS[reason] ?? reason, language)}`;
  }
  if (reason) {
    const tokens = reason
      .split(",")
      .map((part) => part.trim())
      .filter(Boolean);
    if (tokens.length > 0) {
      return joinList(
        language,
        tokens.map((token) => singleReasonTokenText(token, language)),
      );
    }
  }
  return translate("原因未记录", language);
}

function inputBlocks(keys: string[], t: ReturnType<typeof useT>): { label: string; labels: string[] }[] {
  const wanted = new Set(keys);
  const known = new Set<string>(TECHNICAL_INPUT_ITEMS.map((item) => item.key));
  const groups: { label: string; labels: string[] }[] = groupTechnicalInputs(
    TECHNICAL_INPUT_ITEMS.filter((item) => wanted.has(item.key)),
  ).map((group) => ({
    label: t(group.label),
    labels: group.items.map((item) => t(item.label)),
  }));
  const unknown = keys.filter((key) => !known.has(key));
  if (unknown.length) {
    groups.push({
      label: t("未命名块"),
      labels: unknown.map((key) => (LEGACY_INPUT_KEY_LABELS[key] ? t(LEGACY_INPUT_KEY_LABELS[key]) : key)),
    });
  }
  return groups;
}

/** 报告账里的受众摘要：只数这次真的记在账上的已知块。 */
function audienceSummary(keys: string[], t: ReturnType<typeof useT>): string {
  const known = new Set(keys);
  const counts = technicalInputAudienceCounts(TECHNICAL_INPUT_ITEMS.filter((item) => known.has(item.key)));
  return t("{technical} 块仅技术面 · {all} 块全部角色", {
    technical: counts.technical,
    all: counts.all,
  });
}

type DegradationGroup = {
  key: string;
  kind: string;
  reason: string;
  stages: string[];
};

function degradationGroups(
  items: ReportDegradation[],
  t: ReturnType<typeof useT>,
  language: OutputLanguage,
): DegradationGroup[] {
  const groups = new Map<string, DegradationGroup>();
  for (const item of items) {
    const kind = t(item.kind === "input" ? "输入" : "内容");
    const reason = reasonText(item, language);
    const key = `${kind}:${reason}`;
    const stage = formatStageLabel(item.stage_id, language);
    const existing = groups.get(key);
    if (existing) existing.stages.push(stage);
    else groups.set(key, { key, kind, reason, stages: [stage] });
  }
  return [...groups.values()];
}

/** 「本次输入」：报告的制作溯源，只住数据明细折叠层，不进正文。 */
export function InputProvenanceSection({
  provenance,
  contentLanguage,
}: {
  provenance: ReportInputProvenance;
  contentLanguage?: OutputLanguage;
}) {
  const t = useT();
  const language = useUiLanguage();
  const blocks = inputBlocks(provenance.technical_input_keys, t);
  const degradations = degradationGroups(provenance.degradations, t, language);
  const canvasEntries = provenance.canvas_evidence?.entries ?? null;
  const canvasSummary = canvasEntries
    ? t(
        "共 {total} 条 · {readable} 条有可用读数 · {cited} 条被角色引用",
        {
          total: canvasEntries.length,
          readable: canvasEntries.filter((entry) => entry.readout !== "none" && entry.readout_status === "ok").length,
          cited: canvasEntries.filter((entry) => entry.citations.length > 0).length,
        },
        canvasEntries.length === 1 ? "report.canvas_summary.one" : undefined,
      )
    : null;
  return (
    <section className="report-page__rail-section report-input-provenance" aria-label={t("本次输入")}>
      <h4>{t("本次输入")}</h4>
      <div className="report-page__rail-group">
        <dl className="report-page__level-rows">
          <div>
            <dt>{t("分析周期")}</dt>
            <dd>{timeframe(provenance.primary_timeframe, language)}</dd>
          </div>
          <div>
            <dt>{t("参考周期")}</dt>
            <dd>
              {provenance.reference_timeframes.length
                ? provenance.reference_timeframes.map((item) => timeframe(item, language)).join(" / ")
                : t("无")}
            </dd>
          </div>
          <div>
            <dt>{t("目标周期")}</dt>
            <dd>{objectiveText(provenance, language)}</dd>
          </div>
          {provenance.indicator_mode ? (
            <div>
              <dt>{t("指标方案")}</dt>
              <dd>
                {provenance.indicator_mode === "custom"
                  ? t("自定义方案")
                  : provenance.indicator_preset
                    ? `${t("流派预设")} · ${t(formatAnalysisPresetLabel(provenance.indicator_preset))}`
                    : t("流派预设")}
              </dd>
            </div>
          ) : null}
          {provenance.indicator_mode ? (
            <div>
              <dt>{t("使用指标")}</dt>
              <dd>
                {provenance.indicators_used && provenance.indicators_used.length > 0
                  ? provenance.indicators_used.join(" · ")
                  : provenance.indicator_mode === "preset"
                    ? t("未记录")
                    : t("纯裸 K（无技术指标）")}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>

      <div className="report-page__rail-group report-page__rail-group--divided">
        <h5>{t("背景")}</h5>
        {provenance.backgrounds.length ? (
          <table className="report-input-provenance__table">
            <thead>
              <tr>
                <th>{t("周期")}</th>
                <th>{t("角色")}</th>
                <th>{t("截至")}</th>
                <th>{t("来源")}</th>
              </tr>
            </thead>
            <tbody>
              {provenance.backgrounds.map((background) => {
                const row = backgroundRow(background, language);
                return (
                  <tr key={background.timeframe}>
                    <td>{row.timeframe}</td>
                    <td>{row.roles}</td>
                    <td>{row.asOf}</td>
                    <td>{row.source}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <p>{t("未记录")}</p>
        )}
      </div>

      <div className="report-page__rail-group report-page__rail-group--divided">
        <h5>{t("注入块")}</h5>
        {blocks.length ? (
          <>
            <p className="report-input-provenance__audience">{audienceSummary(provenance.technical_input_keys, t)}</p>
            <ul className="report-input-provenance__blocks">
              {blocks.map((group) => (
                <li key={group.label}>
                  <strong>
                    {t(
                      "{label} · {count} 块",
                      { label: group.label, count: group.labels.length },
                      group.labels.length === 1 ? "report.blocks.one" : undefined,
                    )}
                  </strong>
                  <span>{joinList(language, group.labels)}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>{t("未记录")}</p>
        )}
      </div>

      <div className="report-page__rail-group report-page__rail-group--divided">
        <h5>{t("画布输入")}</h5>
        {canvasEntries ? (
          canvasEntries.length ? (
            <>
              <p className="canvas-input__summary">{canvasSummary}</p>
              <CanvasInputRows contentLanguage={contentLanguage} entries={canvasEntries} />
            </>
          ) : provenance.chart_content?.total ? (
            <p>
              {t(
                "旧报告没有逐条画布账（图表内容共 {count} 条）。",
                { count: provenance.chart_content.total },
                provenance.chart_content.total === 1 ? "report.canvas_legacy_total.one" : undefined,
              )}
            </p>
          ) : (
            <p>{t("图上没有资产；这不是数据缺失。")}</p>
          )
        ) : (
          <p>{t("未记录")}</p>
        )}
      </div>

      <div className="report-page__rail-group report-page__rail-group--divided">
        <h5>{t("系统识别结构")}</h5>
        {provenance.recognized_structures == null ? (
          <p>{t("未记录")}</p>
        ) : provenance.recognized_structures.length > 0 ? (
          <ul className="report-input-provenance__degradations" data-testid="report-recognized-structures">
            {provenance.recognized_structures.map((item) => {
              const meta = [
                item.reference_price ? t("参考位 {price}", { price: formatReportNumber(item.reference_price) }) : null,
                item.freshness_label ?? null,
                item.confluence_note ?? null,
              ]
                .filter(Boolean)
                .join(" · ");
              return (
                <li key={item.item_id}>
                  <strong>
                    {`${formatSignalDirectionLabel(item.direction, language)} · `}
                    <span lang={contentLanguage}>{item.title}</span>
                  </strong>
                  {meta ? <span lang={contentLanguage}>{meta}</span> : null}
                </li>
              );
            })}
          </ul>
        ) : (
          <p>{t("当前窗口未识别出高置信度形态或共振带。")}</p>
        )}
      </div>

      <div className="report-page__rail-group report-page__rail-group--divided">
        <h5>{t("降级")}</h5>
        {degradations.length ? (
          <ul className="report-input-provenance__degradations">
            {degradations.map((group) => (
              <li key={group.key}>
                <strong>{`${group.kind} · ${group.reason}`}</strong>
                <span>{joinList(language, group.stages)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p>{t("本次无降级")}</p>
        )}
      </div>
    </section>
  );
}
