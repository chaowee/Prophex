import { Bell, BellRing, Check, ChevronDown, RotateCcw, Trash2, Volume2, VolumeX } from "lucide-react";
import { forwardRef, useEffect, useRef, useState, type FormEvent, type RefObject } from "react";

import type { AnalysisTimeframe, PriceAlertTriggerMode } from "@/generated/gateway-contracts";
import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import {
  canUseDesktopNotifications,
  desktopNotificationPermission,
  requestDesktopNotificationPermission,
  useAlertSoundMuted,
  writeAlertSoundMuted,
} from "@/ui/lib/alert-sound";
import {
  acknowledgeAllPriceAlerts,
  acknowledgePriceAlert,
  createPriceAlert,
  deletePriceAlert,
  rearmPriceAlert,
  usePriceAlerts,
} from "@/ui/lib/alerts-client";
import { isDesktopHost } from "@/ui/lib/desktop-bridge";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { InlineConfirm } from "@/ui/primitives/confirm";
import { TextInput } from "@/ui/primitives/text-input";

import type { ChartPopoverDismissReason } from "./chart-panel-view-types";
import type { ChartAsset } from "./chart-types";
import { useChartPopoverDismiss } from "./use-chart-popover-dismiss";

export const ChartAlertTrigger = forwardRef<HTMLButtonElement, { open: boolean; onToggle: () => void }>(
  function ChartAlertTrigger({ open, onToggle }, ref) {
    const t = useT();
    const alerts = usePriceAlerts();
    const unreadCount = alerts.filter(
      (item) => (item.status === "triggered" || item.status === "triggered_offline") && !item.acknowledged,
    ).length;
    const armedCount = alerts.filter((item) => item.status === "armed").length;
    const displayCount = unreadCount > 0 ? unreadCount : armedCount;

    return (
      <Button
        aria-expanded={open}
        aria-haspopup="dialog"
        data-testid="alert-menu-trigger"
        leadingIcon={
          unreadCount > 0 ? <BellRing aria-hidden="true" size={13} /> : <Bell aria-hidden="true" size={13} />
        }
        onClick={onToggle}
        ref={ref}
        size="dense"
        trailingIcon={<ChevronDown aria-hidden="true" size={13} />}
        variant={open ? "solid" : "ghost"}
      >
        {unreadCount > 0 ? <span aria-hidden="true" className="chart-panel__alert-dot" /> : null}
        {t("提醒 {count}", { count: displayCount })}
      </Button>
    );
  },
);

function formatAlertBounds(item: PriceAlertItem): string {
  return item.price_low === item.price_high ? item.price_low : `${item.price_low}–${item.price_high}`;
}

export function ChartAlertPopover({
  symbol,
  timeframe,
  assets,
  monitoringDegraded = false,
  onLocateAsset,
  onDismiss,
  triggerRef,
}: {
  symbol: string;
  timeframe: string;
  assets: ChartAsset[];
  monitoringDegraded?: boolean;
  onLocateAsset: (asset: ChartAsset) => void;
  onDismiss: (reason: ChartPopoverDismissReason) => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
}) {
  const t = useT();
  const language = useUiLanguage();
  const rootRef = useRef<HTMLDivElement>(null);
  const alerts = usePriceAlerts();
  const soundMuted = useAlertSoundMuted();
  const [priceInput, setPriceInput] = useState("");
  const [triggerMode, setTriggerMode] = useState<PriceAlertTriggerMode>("touch");
  const [submitting, setSubmitting] = useState(false);
  const [ackingAll, setAckingAll] = useState(false);
  const [busyAlertIds, setBusyAlertIds] = useState<Set<string>>(() => new Set());
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notifPerm, setNotifPerm] = useState(() => desktopNotificationPermission());
  const busyAlertIdsRef = useRef<Set<string>>(new Set());

  const runAlertAction = (alertId: string, action: () => Promise<unknown>) => {
    if (busyAlertIdsRef.current.has(alertId)) return;
    busyAlertIdsRef.current.add(alertId);
    setBusyAlertIds(new Set(busyAlertIdsRef.current));
    setErrorMsg(null);
    void action()
      .catch((error: unknown) => {
        setErrorMsg(formatErrorFact(gatewayErrorFact(error, "触价提醒")));
      })
      .finally(() => {
        busyAlertIdsRef.current.delete(alertId);
        setBusyAlertIds(new Set(busyAlertIdsRef.current));
      });
  };

  useChartPopoverDismiss({ onDismiss, panelRef: rootRef, triggerRef });
  useEffect(() => rootRef.current?.focus(), []);

  const unreadCount = alerts.filter(
    (item) => (item.status === "triggered" || item.status === "triggered_offline") && !item.acknowledged,
  ).length;

  const sortedAlerts = [...alerts].sort((a, b) => {
    const aUnread = (a.status === "triggered" || a.status === "triggered_offline") && !a.acknowledged ? 0 : 1;
    const bUnread = (b.status === "triggered" || b.status === "triggered_offline") && !b.acknowledged ? 0 : 1;
    if (aUnread !== bUnread) return aUnread - bUnread;
    const aHere = a.symbol === symbol ? 0 : 1;
    const bHere = b.symbol === symbol ? 0 : 1;
    if (aHere !== bHere) return aHere - bHere;
    return b.updated_at.localeCompare(a.updated_at);
  });

  const handleCreateManual = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;
    const trimmed = priceInput.trim();
    const num = Number(trimmed);
    if (!trimmed || !Number.isFinite(num) || num <= 0) {
      setErrorMsg(t("价格无效：请输入大于 0 的有限数值。"));
      return;
    }
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await createPriceAlert({
        symbol,
        timeframe: timeframe as AnalysisTimeframe,
        source_kind: "manual",
        label: t("价位 {price}", { price: trimmed }),
        trigger_mode: triggerMode,
        condition: "cross_any",
        price_low: trimmed,
      });
      setPriceInput("");
    } catch (error: unknown) {
      setErrorMsg(formatErrorFact(gatewayErrorFact(error, "触价提醒")));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      aria-label={t("触价提醒列表")}
      className="chart-panel__layer-popover chart-panel__alert-popover"
      data-chart-popover=""
      data-overlay-surface=""
      data-testid="alert-popover"
      ref={rootRef}
      role="group"
      tabIndex={-1}
    >
      <div className="chart-panel__layer-popover-head">
        <span className="chart-panel__indicator-group-title">
          {t("本机触价提醒（{count}）", { count: alerts.length })}
        </span>
        <div className="chart-panel__layer-actions">
          {!isDesktopHost() && canUseDesktopNotifications() && notifPerm === "default" ? (
            <Button
              size="dense"
              variant="ghost"
              onClick={() => {
                void requestDesktopNotificationPermission().then(setNotifPerm);
              }}
            >
              {t("授权横幅")}
            </Button>
          ) : null}
          {unreadCount > 0 ? (
            <Button
              disabled={ackingAll}
              size="dense"
              variant="ghost"
              onClick={() => {
                if (ackingAll) return;
                setAckingAll(true);
                setErrorMsg(null);
                void acknowledgeAllPriceAlerts()
                  .catch((error: unknown) => {
                    setErrorMsg(formatErrorFact(gatewayErrorFact(error, "触价提醒")));
                  })
                  .finally(() => {
                    setAckingAll(false);
                  });
              }}
            >
              {t("全部已读")}
            </Button>
          ) : null}
          <button
            type="button"
            className="chart-panel__layer-icon-btn"
            aria-label={soundMuted ? t("开启提醒提示音") : t("静音提醒提示音")}
            aria-pressed={soundMuted}
            title={soundMuted ? t("提示音已静音，点击开启") : t("点击静音提示音")}
            onClick={() => writeAlertSoundMuted(!soundMuted)}
          >
            {soundMuted ? <VolumeX aria-hidden="true" size={13} /> : <Volume2 aria-hidden="true" size={13} />}
          </button>
        </div>
      </div>

      <form className="chart-panel__alert-form" onSubmit={(e) => void handleCreateManual(e)}>
        <TextInput
          aria-label={t("提醒触发价格")}
          className="type-data-md flex-1 min-w-0"
          data-testid="alert-manual-price-input"
          inputMode="decimal"
          placeholder={t("输入 {symbol} 提醒价位…", { symbol })}
          size="dense"
          value={priceInput}
          onChange={(e) => setPriceInput(e.target.value)}
        />
        <Button
          aria-pressed={triggerMode === "close"}
          size="dense"
          type="button"
          variant={triggerMode === "close" ? "solid" : "quiet"}
          onClick={() => setTriggerMode((m) => (m === "touch" ? "close" : "touch"))}
          title={triggerMode === "close" ? t("按当前周期收盘确认触发") : t("盘中触价立即触发")}
        >
          {triggerMode === "close" ? t("收盘") : t("触价")}
        </Button>
        <Button data-testid="alert-manual-submit" disabled={submitting} size="dense" type="submit" variant="solid">
          {t("设防")}
        </Button>
      </form>
      {errorMsg ? (
        <p className="chart-panel__alert-error" role="alert">
          {errorMsg}
        </p>
      ) : null}
      {monitoringDegraded && sortedAlerts.some((item) => item.status === "armed") ? (
        <p className="chart-panel__indicator-empty" data-testid="alert-monitoring-degraded-note">
          {t("实时行情未就绪，已设防提醒将在行情恢复后自动补查。")}
        </p>
      ) : null}

      {sortedAlerts.length === 0 ? (
        <p className="chart-panel__indicator-empty">
          {t("暂无触价提醒。可在上方输入价位，或在水平线、矩形、锚定 VWAP 上点铃铛设防。")}
        </p>
      ) : (
        <ul className="chart-panel__layer-list">
          {sortedAlerts.map((item) => {
            const isUnread = (item.status === "triggered" || item.status === "triggered_offline") && !item.acknowledged;
            const boundAsset =
              item.symbol === symbol && item.asset_id ? assets.find((a) => a.asset_id === item.asset_id) : undefined;
            const statusText =
              item.status === "armed"
                ? monitoringDegraded
                  ? t("待行情恢复")
                  : t("监控中")
                : item.status === "paused"
                  ? t("已暂停")
                  : item.status === "triggered_offline"
                    ? t("离线已越界")
                    : t("已触发");
            const modeText =
              item.trigger_mode === "close"
                ? t("{timeframe} 收盘", { timeframe: formatTimeframeLabel(item.timeframe, language) })
                : t("触价");
            const isInteractive = isUnread || Boolean(boundAsset);
            const rowContent = (
              <>
                <span className="chart-panel__layer-meta">
                  <span className="chart-panel__layer-title">{`${item.symbol} · ${item.label}`}</span>
                  <span className="chart-panel__layer-sub">
                    {`${formatAlertBounds(item)} · ${modeText}${
                      item.triggered_price ? ` · ${t("触发价 {price}", { price: item.triggered_price })}` : ""
                    }`}
                  </span>
                </span>
                <span className="chart-panel__layer-badge">{statusText}</span>
              </>
            );
            return (
              <li key={item.alert_id} className="chart-panel__alert-row-wrap">
                <div className={`chart-panel__layer-row${isUnread ? " is-selected" : ""}`}>
                  {isInteractive ? (
                    <button
                      type="button"
                      className="chart-panel__layer-locate"
                      disabled={busyAlertIds.has(item.alert_id)}
                      onClick={() => {
                        if (isUnread) {
                          runAlertAction(item.alert_id, () => acknowledgePriceAlert(item.alert_id));
                        }
                        if (boundAsset) {
                          onLocateAsset(boundAsset);
                          onDismiss("outside");
                        }
                      }}
                    >
                      {rowContent}
                    </button>
                  ) : (
                    <div className="chart-panel__layer-locate chart-panel__layer-locate--static">{rowContent}</div>
                  )}
                  <div className="chart-panel__layer-actions">
                    {isUnread ? (
                      <button
                        type="button"
                        className="chart-panel__layer-icon-btn"
                        aria-label={t("标记提醒已读")}
                        disabled={busyAlertIds.has(item.alert_id)}
                        title={t("标为已读")}
                        onClick={() => runAlertAction(item.alert_id, () => acknowledgePriceAlert(item.alert_id))}
                      >
                        <Check aria-hidden="true" size={13} />
                      </button>
                    ) : null}
                    {item.status !== "armed" ? (
                      <button
                        type="button"
                        className="chart-panel__layer-icon-btn"
                        aria-label={item.status === "paused" ? t("重新启用提醒") : t("重新设防提醒")}
                        disabled={busyAlertIds.has(item.alert_id)}
                        title={item.status === "paused" ? t("重新启用") : t("重新设防")}
                        onClick={() => runAlertAction(item.alert_id, () => rearmPriceAlert(item.alert_id))}
                      >
                        <RotateCcw aria-hidden="true" size={13} />
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="chart-panel__layer-icon-btn chart-panel__layer-delete"
                      aria-label={t("删除提醒")}
                      aria-expanded={confirmDeleteId === item.alert_id}
                      title={t("删除")}
                      onClick={() =>
                        setConfirmDeleteId((current) => (current === item.alert_id ? null : item.alert_id))
                      }
                    >
                      <Trash2 aria-hidden="true" size={13} />
                    </button>
                  </div>
                </div>
                {confirmDeleteId === item.alert_id ? (
                  <InlineConfirm
                    busy={deletingId === item.alert_id}
                    confirmLabel={t("确认删除")}
                    message={t("删除这条触价提醒？此操作不可撤销。")}
                    onCancel={() => setConfirmDeleteId(null)}
                    onConfirm={() => {
                      if (deletingId === item.alert_id) return;
                      setDeletingId(item.alert_id);
                      setErrorMsg(null);
                      void deletePriceAlert(item.alert_id)
                        .then(() => {
                          setConfirmDeleteId(null);
                        })
                        .catch((error: unknown) => {
                          setErrorMsg(formatErrorFact(gatewayErrorFact(error, "触价提醒")));
                        })
                        .finally(() => {
                          setDeletingId(null);
                        });
                    }}
                  />
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
