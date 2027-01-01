import { useEffect, useRef } from "react";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import { notifyDesktopIfPermitted, playAlertChime } from "@/ui/lib/alert-sound";
import {
  getAlertStreamStatus,
  loadPriceAlerts,
  notifyLiveAlertTriggered,
  subscribeAlertStreamOpened,
  subscribeAlertStreamStatus,
  subscribeLiveAlertTriggered,
} from "@/ui/lib/alerts-client";
import {
  isDesktopHost,
  notifyDesktopStateChanged,
  subscribeDesktopAlertsChanged,
  subscribeDesktopSoundMutedChanged,
} from "@/ui/lib/desktop-bridge";
import { keyFact } from "@/ui/lib/gateway-client";
import { useT, zhKey } from "@/ui/lib/i18n/ui-language";
import { createLogger } from "@/ui/lib/logger";
import type { AlertStreamStatus } from "@/ui/lib/market-contracts";
import { writeUiPreferenceRaw } from "@/ui/lib/ui-preferences-store";
import { useNotify } from "@/ui/notifications/notification-contract";

const log = createLogger("alert-bridge");

function isTriggeredAlert(item: PriceAlertItem): boolean {
  return item.status === "triggered" || item.status === "triggered_offline";
}

function triggeredAlertSignature(item: PriceAlertItem): string {
  return `${item.alert_id}:${item.status}:${item.updated_at}:${item.triggered_at ?? ""}`;
}

/**
 * 本机触价提醒通知桥：
 * - 网关就绪后拉取一次提醒快照，若存在停机期间越界的未读提醒（`triggered_offline`），如实弹出一次汇总提示；
 * - 独立提醒事件通道收到 `alert_triggered` 帧时，同步播双音提示音、可选桌面通知与应用内通知横幅。
 */
export function AlertNotificationBridge({ gatewayConnected }: { gatewayConnected: boolean | null }) {
  const t = useT();
  const notifications = useNotify();
  const offlineReportedRef = useRef(false);
  const knownTriggeredRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    if (!gatewayConnected) return;
    let cancelled = false;
    void loadPriceAlerts()
      .then((items) => {
        if (cancelled) return;
        for (const item of items) {
          if (isTriggeredAlert(item)) knownTriggeredRef.current.add(triggeredAlertSignature(item));
        }
        notifications.dismissByKey("alerts-bootstrap-failed");
        if (offlineReportedRef.current) return;
        const offlineItems = items.filter((item) => item.status === "triggered_offline" && !item.acknowledged);
        if (offlineItems.length > 0) {
          offlineReportedRef.current = true;
          notifications.success(
            keyFact("离线期间已有 {count} 条触价提醒越界，请在画布「提醒」浮层查看。", { count: offlineItems.length }),
            { key: "alerts-offline-summary", dismissAfterMs: 8_000 },
          );
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          log.warn("Initial price alerts bootstrap failed", { error: String(error) });
          notifications.error(keyFact("本机触价提醒列表初始化未读到，已设防提醒与离线越界状态暂未同步。"), {
            key: "alerts-bootstrap-failed",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [gatewayConnected, notifications]);

  useEffect(() => {
    const unsubMute = subscribeDesktopSoundMutedChanged((muted) => {
      writeUiPreferenceRaw("alert_sound_muted", muted, { broadcast: false });
    });
    const unsubAlerts = subscribeDesktopAlertsChanged(() => {
      void loadPriceAlerts().catch((error: unknown) => {
        log.debug("Desktop alert sync reload failed", { error: String(error) });
      });
    });
    const onSettingsUpdated = () => notifyDesktopStateChanged();
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => {
      unsubMute();
      unsubAlerts();
      window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
    };
  }, []);

  useEffect(() => {
    const applyStreamStatus = (status: AlertStreamStatus) => {
      if (status === "auth_failed") {
        notifications.error(keyFact("提醒事件通道鉴权失败，触价提醒无法实时送达；请检查本机 token 后重开 Prophex。"), {
          key: "alert-stream-failed",
        });
      } else if (status === "server_busy") {
        notifications.error(keyFact("提醒事件通道已满，触价提醒暂时无法实时送达；稍后会自动重连。"), {
          key: "alert-stream-failed",
        });
      } else if (status === "connected") {
        notifications.dismissByKey("alert-stream-failed");
      }
    };
    applyStreamStatus(getAlertStreamStatus());
    return subscribeAlertStreamStatus(applyStreamStatus);
  }, [notifications]);

  useEffect(() => {
    return subscribeAlertStreamOpened((reconnected) => {
      if (!reconnected) return;
      void loadPriceAlerts()
        .then((items) => {
          for (const item of items) {
            if (!isTriggeredAlert(item)) continue;
            const signature = triggeredAlertSignature(item);
            if (knownTriggeredRef.current.has(signature)) continue;
            knownTriggeredRef.current.add(signature);
            if (!item.acknowledged) notifyLiveAlertTriggered(item);
          }
        })
        .catch((error: unknown) => {
          log.debug("Alert stream reconnect reconciliation failed", { error: String(error) });
        });
    });
  }, []);

  useEffect(() => {
    return subscribeLiveAlertTriggered((alert) => {
      if (isTriggeredAlert(alert)) knownTriggeredRef.current.add(triggeredAlertSignature(alert));
      const priceText = alert.triggered_price ?? alert.price_low;
      const bodyKey =
        alert.status === "triggered_offline"
          ? zhKey("离线期间已越界：{symbol} · {label}（{price}）")
          : zhKey("触价提醒：{symbol} · {label}（{price}）");
      const bodyParams = {
        symbol: alert.symbol,
        label: alert.label,
        price: priceText,
      };
      if (!isDesktopHost()) {
        playAlertChime();
        notifyDesktopIfPermitted("Prophex", t(bodyKey, bodyParams));
      }
      notifications.success(keyFact(bodyKey, bodyParams), {
        key: `price-alert-${alert.alert_id}`,
        dismissAfterMs: 8_000,
      });
    });
  }, [notifications, t]);

  return null;
}
