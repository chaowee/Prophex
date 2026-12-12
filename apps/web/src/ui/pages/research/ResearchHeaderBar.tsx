import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";
import { OverlayPresence } from "@/ui/primitives/overlay-presence/OverlayPresence";

import { RESEARCH_SOURCE_HEALTH_LABELS, type MacroSourceStatusItem } from "./research-types";

export interface ResearchHeaderBarProps {
  focusSymbol: string | null;
  onFocusSymbolChange: (symbol: string | null) => void;
  watchlistSymbols: string[];
  sources: MacroSourceStatusItem[];
  marketRuntimeAlert?: string | null;
  webEnabled: boolean;
  onWebEnabledChange: (next: boolean) => void;
  syncingMacro: boolean;
  onSyncMacro: () => void;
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
  syncingMacro,
  onSyncMacro,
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
  const sourcePopoverHint =
    restrictedCount > 0
      ? t("存在地区受限源：衍生品接口常限制美/加/英/荷/新/港/日出口，建议切至台湾或非受限欧洲节点后点「刷新外部源」。")
      : rateLimitedCount > 0
        ? t("存在限流冷却源：热门共享出口易触发 429，建议切换较冷门节点后点「刷新外部源」清除等待。")
        : t("切换系统代理出口后，受限源冷却会自动失效；重新点「刷新外部源」即可恢复。");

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
            {restrictedCount > 0
              ? t("数据源 · {count} 项受限", { count: restrictedCount })
              : t("数据源 {ok}/{total}", { ok: okCount, total: Math.max(sources.length, 3) })}
          </Button>
          <OverlayPresence open={openMenu === "sources"}>
            <div
              className="research-popover research-popover--wide"
              data-overlay-surface=""
              role="dialog"
              aria-label={t("外部公开数据源健康状态")}
            >
              <div className="research-popover__title">{t("免费公开数据源状态")}</div>
              <ul className="research-source-list">
                {sources.map((src) => (
                  <li key={src.source} className="research-source-list__row">
                    <span>{src.source.toUpperCase()}</span>
                    <em>{t(RESEARCH_SOURCE_HEALTH_LABELS[src.health])}</em>
                  </li>
                ))}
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

        <Button size="dense" variant="quiet" disabled={syncingMacro} onClick={onSyncMacro}>
          {syncingMacro ? t("正在刷新…") : t("刷新外部源")}
        </Button>
      </div>
    </header>
  );
}
