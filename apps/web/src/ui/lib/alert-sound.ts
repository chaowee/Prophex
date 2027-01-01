import { notifyDesktopStateChanged } from "@/ui/lib/desktop-bridge";
import { createLogger } from "@/ui/lib/logger";
import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

const log = createLogger("alert-sound");

function resolveMuted(raw: unknown): boolean {
  return raw === true;
}

function readAlertSoundMuted(): boolean {
  return resolveMuted(readUiPreferenceRaw("alert_sound_muted"));
}

export function useAlertSoundMuted(): boolean {
  return useUiPreference("alert_sound_muted", resolveMuted);
}

export function writeAlertSoundMuted(muted: boolean): void {
  // 等待 PUT /ui-preferences/alert_sound_muted 落库后再唤醒 Rust 拉取托盘摘要，消除静音状态竞态窗口。
  void writeUiPreference("alert_sound_muted", muted, { userInitiated: true }).finally(() => {
    notifyDesktopStateChanged();
  });
}

/** 与 Rust 桌面壳内嵌的是同一份 `apps/web/public/alert-chime.wav`。 */
export function playAlertChime(): void {
  if (readAlertSoundMuted()) return;
  if (typeof Audio === "undefined") return;
  try {
    const audio = new Audio("/alert-chime.wav");
    void audio.play().catch((error: unknown) => {
      log.debug("Alert chime playback deferred by autoplay policy", { error: String(error) });
    });
  } catch (error) {
    log.debug("Alert chime skipped", { error: String(error) });
  }
}

export function canUseDesktopNotifications(): boolean {
  return typeof globalThis !== "undefined" && "Notification" in globalThis;
}

export function desktopNotificationPermission(): NotificationPermission | "unsupported" {
  if (!canUseDesktopNotifications()) return "unsupported";
  return Notification.permission;
}

export async function requestDesktopNotificationPermission(): Promise<NotificationPermission | "unsupported"> {
  if (!canUseDesktopNotifications()) return "unsupported";
  try {
    return await Notification.requestPermission();
  } catch (error) {
    log.debug("Desktop notification permission request failed", { error: String(error) });
    return Notification.permission;
  }
}

/**
 * 标准浏览器桌面通知（`127.0.0.1` 安全上下文原生支持，零系统注册表污染）。
 * 仅在用户已授权 `granted` 时发送。
 */
export function notifyDesktopIfPermitted(title: string, body: string): void {
  if (!canUseDesktopNotifications() || Notification.permission !== "granted") return;
  try {
    new Notification(title, { body, silent: true });
  } catch (error) {
    log.debug("Desktop notification skipped", { error: String(error) });
  }
}
