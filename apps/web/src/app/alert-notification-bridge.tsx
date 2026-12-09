import { useEffect, useRef } from "react";

import { notifyDesktopIfPermitted, playAlertChime } from "@/ui/lib/alert-sound";
import { loadPriceAlerts, subscribeLiveAlertTriggered } from "@/ui/lib/alerts-client";
import {
  isDesktopHost,
  notifyDesktopStateChanged,
  subscribeDesktopAlertsChanged,
  subscribeDesktopSoundMutedChanged,
} from "@/ui/lib/desktop-bridge";
import { useT } from "@/ui/lib/i18n/ui-language";
import { createLogger } from "@/ui/lib/logger";
import { writeUiPreferenceRaw } from "@/ui/lib/ui-preferences-store";
import { useNotify } from "@/ui/notifications/notification-contract";

const log = createLogger("alert-bridge");

/**
 * 本机触价提醒通知桥：
 * - 网关就绪后拉取一次提醒快照，若存在停机期间越界的未读提醒（`triggered_offline`），如实弹出一次汇总提示；
 * - 实时流收到 `alert_triggered` 帧时，同步播双音提示音、可选桌面通知与应用内通知横幅。
 */
export function AlertNotificationBridge({ gatewayConnected }: { gatewayConnected: boolean | null }) {
  const t = useT();
  const notifications = useNotify();
  const offlineReportedRef = useRef(false);

  useEffect(() => {
    if (!gatewayConnected) return;
    let cancelled = false;
    void loadPriceAlerts()
      .then((items) => {
        if (cancelled) return;
        notifications.dismissByKey("alerts-bootstrap-failed");
        if (offlineReportedRef.current) return;
        const offlineItems = items.filter((item) => item.status === "triggered_offline" && !item.acknowledged);
        if (offlineItems.length > 0) {
          offlineReportedRef.current = true;
          notifications.success(
            t("离线期间已有 {count} 条触价提醒越界，请在画布「提醒」浮层查看。", { count: offlineItems.length }),
            { key: "alerts-offline-summary", dismissAfterMs: 8_000 },
          );
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          log.warn("Initial price alerts bootstrap failed", { error: String(error) });
          notifications.error(t("本机触价提醒列表初始化未读到，已设防提醒与离线越界状态暂未同步。"), {
            key: "alerts-bootstrap-failed",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [gatewayConnected, notifications, t]);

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
    return subscribeLiveAlertTriggered((alert) => {
      const priceText = alert.triggered_price ?? alert.price_low;
      const body =
        alert.status === "triggered_offline"
          ? t("离线期间已越界：{symbol} · {label}（{price}）", {
              symbol: alert.symbol,
              label: alert.label,
              price: priceText,
            })
          : t("触价提醒：{symbol} · {label}（{price}）", {
              symbol: alert.symbol,
              label: alert.label,
              price: priceText,
            });
      if (!isDesktopHost()) {
        playAlertChime();
        notifyDesktopIfPermitted("Prophex", body);
      }
      notifications.success(body, {
        key: `price-alert-${alert.alert_id}`,
        dismissAfterMs: 8_000,
      });
    });
  }, [notifications, t]);

  return null;
}
