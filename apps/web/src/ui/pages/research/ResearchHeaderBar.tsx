import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

import { RESEARCH_SOURCE_HEALTH_LABELS, RESEARCH_SYNC_JOB_SOURCE_LABELS } from "./research-types";
import type { MacroSourceStatusItem, ResearchSyncJob } from "@/generated/gateway-response-contracts";

interface ResearchHeaderBarProps {
  focusSymbol: string | null;
  onFocusSymbolChange: (symbol: string | null) => void;
  watchlistSymbols: string[];
  sources: MacroSourceStatusItem[];
  marketRuntimeAlert?: string | null;
  webEnabled: boolean;
  onWebEnabledChange: (next: boolean) => void;
  syncJob?: ResearchSyncJob | null;
  syncCancelling?: boolean;
  syncPollError?: boolean;
  syncingMacro: boolean;
  onSyncMacro: (force?: boolean) => void;
  onRequestForceSyncMacro?: () => void;
  onCancelSyncJob?: () => void;
  onCopyExternalBundle: () => void;
  onOpenImportModal: () => void;
}

export function ResearchHeaderBar({
  focusSymbol,
  onFocusSymbolChange,
  watchlistSymbols,
  sources,
  marketRuntimeAlert = null,
  webEnabled,
  onWebEnabledChange,
  syncJob = null,
  syncCancelling = false,
  syncPollError = false,
  syncingMacro,
  onSyncMacro,
  onRequestForceSyncMacro,
  onCancelSyncJob,
  onCopyExternalBundle,
  onOpenImportModal,
}: ResearchHeaderBarProps) {
  const t = useT();
  const [openMenu, setOpenMenu] = useState<"scope" | "sources" | "external" | null>(null);
  const wrapRef = useRef<HTMLElement | null>(null);
  const scopeBtnRef = useRef<HTMLButtonElement | null>(null);
  const sourcesBtnRef = useRef<HTMLButtonElement | null>(null);
  const externalBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!openMenu) return;
    const onPointerDown = (event: PointerEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(event.target as Node)) {
        setOpenMenu(null);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        const trigger =
          openMenu === "scope"
            ? scopeBtnRef.current
            : openMenu === "sources"
              ? sourcesBtnRef.current
              : externalBtnRef.current;
        setOpenMenu(null);
        trigger?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [openMenu]);

  const scopeOptions = Array.from(new Set(["BTCUSDT", ...watchlistSymbols]));
  const okCount = sources.filter((s) => s.health === "ok" || s.health === "cached").length;
  const restrictedCount = sources.filter((s) => s.health === "region_restricted").length;
  const rateLimitedCount = sources.filter((s) => s.health === "rate_limited").length;
  const macroJob = syncJob?.kind === "macro" ? syncJob : null;
  const macroJobSourceMap = new Map((macroJob?.sources ?? []).map((item) => [item.source, item]));
  const hasMacroErrors =
    Boolean(macroJob && (macroJob.status === "failed" || macroJob.sources.some((s) => s.status === "error"))) ||
    sources.some((s) => s.health === "error" || s.health === "region_restricted" || s.health === "rate_limited");
  const sourcePopoverHint =
    restrictedCount > 0
      ? t("存在地区受限源：衍生品接口常限制美/加/英/荷/新/港/日出口，建议切至台湾或非受限欧洲节点后点「刷新外部源」。")
      : rateLimitedCount > 0
        ? t("存在限流冷却源：热门共享出口易触发 429，建议切换较冷门节点后点「刷新外部源」清除等待。")
        : t("切换系统代理出口后，受限源冷却会自动失效；重新点「刷新外部源」即可恢复。");

  const sourcesTriggerLabel = syncingMacro
    ? t("同步中 {done}/{total}", {
        done: macroJob?.progress.done ?? 0,
        total: Math.max(macroJob?.progress.total ?? 3, 1),
      })
    : restrictedCount > 0
      ? t("数据源 · {count} 项受限", { count: restrictedCount })
      : t("数据源 {ok}/{total}", { ok: okCount, total: Math.max(sources.length, 3) });

  const sourceRows: MacroSourceStatusItem[] =
    sources.length > 0
      ? sources
      : (["fred", "yahoo", "deribit"] as const).map((source) => ({
          source,
          health: "never_synced",
          last_success_at: null,
          latest_data_date: null,
          last_error_code: null,
          last_error_detail: null,
          cooldown_until: null,
        }));

  return (
    <header className="page-head research-cockpit__head" ref={wrapRef}>
      <div className="research-cockpit__title-group">
        <h1 className="research-cockpit__title">{t("战略研究")}</h1>
        <div className="research-popover-anchor">
          <Button
            ref={scopeBtnRef}
            className={`research-popover-trigger${openMenu === "scope" ? " is-open" : ""}`}
            size="dense"
            variant="quiet"
            aria-haspopup="menu"
            aria-expanded={openMenu === "scope"}
            trailingIcon={<ChevronDown size={13} aria-hidden="true" className="research-popover-trigger__chevron" />}
            onClick={() => setOpenMenu((cur) => (cur === "scope" ? null : "scope"))}
          >
            {focusSymbol ? t("焦点标的：{symbol}", { symbol: focusSymbol }) : t("全市场 · BTC 基准")}
          </Button>
          <OverlayPresence open={openMenu === "scope"}>
            <div className="research-popover" data-overlay-surface="" role="menu" aria-label={t("切换研究视角")}>
              <button
                type="button"
                role="menuitem"
                className={`research-popover__item${focusSymbol === null ? " is-active" : ""}`}
                onClick={() => {
                  onFocusSymbolChange(null);
                  setOpenMenu(null);
                  scopeBtnRef.current?.focus();
                }}
              >
                <strong>{t("全市场 · BTC 基准")}</strong>
                <span>{t("全局宏观与大盘总基调，产出的战略基线覆盖所有自选标的")}</span>
              </button>
              {scopeOptions.map((sym) => (
                <button
                  key={sym}
                  type="button"
                  role="menuitem"
                  className={`research-popover__item${focusSymbol === sym ? " is-active" : ""}`}
                  onClick={() => {
                    onFocusSymbolChange(sym);
                    setOpenMenu(null);
                    scopeBtnRef.current?.focus();
                  }}
                >
                  <strong>{sym}</strong>
                  <span>{t("叠加 {symbol} 独立筹码地形与历史基率", { symbol: sym })}</span>
                </button>
              ))}
            </div>
          </OverlayPresence>
        </div>
      </div>

      <div className="page-head__actions research-cockpit__actions">
        <div className="research-popover-anchor">
          <Button
            ref={sourcesBtnRef}
            className={`research-popover-trigger${openMenu === "sources" ? " is-open" : ""}`}
            size="dense"
            variant="quiet"
            aria-haspopup="dialog"
            aria-expanded={openMenu === "sources"}
            trailingIcon={<ChevronDown size={13} aria-hidden="true" className="research-popover-trigger__chevron" />}
            onClick={() => setOpenMenu((cur) => (cur === "sources" ? null : "sources"))}
          >
            {sourcesTriggerLabel}
          </Button>
          <OverlayPresence open={openMenu === "sources"}>
            <div
              className="research-popover research-popover--wide"
              data-overlay-surface=""
              role="dialog"
              aria-label={t("外部公开数据源健康状态")}
            >
              <div className="research-popover__title">{t("免费公开数据源状态")}</div>
              {syncingMacro && macroJob ? (
                <div className="research-popover__sync-status" role="status">
                  <span className="shimmer-text">
                    {t("同步中 · {detail}", {
                      detail: macroJob.detail ?? `${macroJob.progress.done}/${macroJob.progress.total}`,
                    })}
                  </span>
                  {syncPollError ? (
                    <span className="research-popover__poll-warn">{t("进度获取失败，正在重试")}</span>
                  ) : null}
                </div>
              ) : null}
              <ul className="research-source-list">
                {sourceRows.map((src) => {
                  const jobSrc = macroJobSourceMap.get(src.source);
                  const jobLabel = jobSrc
                    ? jobSrc.status === "skipped" && jobSrc.detail === "cooldown"
                      ? t("限流冷却中")
                      : jobSrc.status === "running" && jobSrc.detail
                        ? `${t(RESEARCH_SYNC_JOB_SOURCE_LABELS[jobSrc.status])} · ${jobSrc.detail}`
                        : jobSrc.error_code
                          ? `${t(RESEARCH_SYNC_JOB_SOURCE_LABELS[jobSrc.status])} (${jobSrc.error_code})`
                          : t(RESEARCH_SYNC_JOB_SOURCE_LABELS[jobSrc.status])
                    : null;
                  const healthLabel = src.last_error_code
                    ? `${t(RESEARCH_SOURCE_HEALTH_LABELS[src.health])} (${src.last_error_code})`
                    : t(RESEARCH_SOURCE_HEALTH_LABELS[src.health]);
                  return (
                    <li key={src.source} className="research-source-list__row">
                      <span>{src.source.toUpperCase()}</span>
                      <em>{syncingMacro || jobSrc?.status === "error" ? (jobLabel ?? healthLabel) : healthLabel}</em>
                    </li>
                  );
                })}
              </ul>
              {marketRuntimeAlert ? (
                <p className="research-popover__alert" role="alert">
                  {t("实时行情提示：{detail}", { detail: marketRuntimeAlert })}
                </p>
              ) : null}
              <div className="research-source-web-row">
                <div className="research-source-web-row__copy">
                  <strong>{t("联网交叉验真")}</strong>
                  <span>{t("生成研报时自动检索宏观事件与新闻，异常时自动回退本地数据")}</span>
                </div>
                <Button
                  type="button"
                  size="dense"
                  variant={webEnabled ? "solid" : "quiet"}
                  aria-pressed={webEnabled}
                  onClick={() => onWebEnabledChange(!webEnabled)}
                >
                  {webEnabled ? t("已开启") : t("已关闭")}
                </Button>
              </div>
              <p className="research-popover__hint">{sourcePopoverHint}</p>
              <div className="research-popover__sync-actions">
                {syncingMacro && onCancelSyncJob ? (
                  <Button size="dense" variant="quiet" disabled={syncCancelling} onClick={onCancelSyncJob}>
                    {syncCancelling ? t("正在取消…") : t("取消同步")}
                  </Button>
                ) : (
                  <>
                    {hasMacroErrors ? (
                      <Button
                        size="dense"
                        variant="quiet"
                        onClick={() => {
                          setOpenMenu(null);
                          onSyncMacro(false);
                        }}
                      >
                        {t("重试失败源")}
                      </Button>
                    ) : null}
                    <Button
                      size="dense"
                      variant="quiet"
                      onClick={() => {
                        setOpenMenu(null);
                        if (onRequestForceSyncMacro) {
                          onRequestForceSyncMacro();
                        } else {
                          onSyncMacro(true);
                        }
                      }}
                    >
                      {t("强制全量重拉")}
                    </Button>
                  </>
                )}
              </div>
            </div>
          </OverlayPresence>
        </div>

        <div className="research-popover-anchor">
          <Button
            ref={externalBtnRef}
            className={`research-popover-trigger${openMenu === "external" ? " is-open" : ""}`}
            size="dense"
            variant="quiet"
            aria-haspopup="menu"
            aria-expanded={openMenu === "external"}
            trailingIcon={<ChevronDown size={13} aria-hidden="true" className="research-popover-trigger__chevron" />}
            onClick={() => setOpenMenu((cur) => (cur === "external" ? null : "external"))}
          >
            {t("外部 AI")}
          </Button>
          <OverlayPresence open={openMenu === "external"}>
            <div
              className="research-popover research-popover--wide"
              data-overlay-surface=""
              role="menu"
              aria-label={t("外部 SOTA 模型协作")}
            >
              <button
                type="button"
                role="menuitem"
                className="research-popover__item"
                onClick={() => {
                  setOpenMenu(null);
                  externalBtnRef.current?.focus();
                  onCopyExternalBundle();
                }}
              >
                <strong>{t("复制事实包给外部 AI")}</strong>
                <span>{t("复制完整确定性数据与导入规范，并同步刷新本地免密钥快照文件")}</span>
              </button>
              <button
                type="button"
                role="menuitem"
                className="research-popover__item"
                onClick={() => {
                  setOpenMenu(null);
                  onOpenImportModal();
                }}
              >
                <strong>{t("导入外部研报与基线")}</strong>
                <span>{t("粘贴 Antigravity / Claude / Gemini 等 SOTA 输出的 JSON 研报并落库")}</span>
              </button>
            </div>
          </OverlayPresence>
        </div>

        <Button size="dense" variant="quiet" disabled={syncingMacro} onClick={() => onSyncMacro(false)}>
          {syncingMacro ? t("正在刷新…") : t("刷新外部源")}
        </Button>
      </div>
    </header>
  );
}
