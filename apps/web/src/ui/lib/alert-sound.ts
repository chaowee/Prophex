import { notifyDesktopStateChanged } from "@/ui/lib/desktop-bridge";
import { createLogger } from "@/ui/lib/logger";
import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

const log = createLogger("alert-sound");

function resolveMuted(raw: unknown): boolean {
  return raw === true;
}

export function readAlertSoundMuted(): boolean {
  return resolveMuted(readUiPreferenceRaw("alert_sound_muted"));
}

export function useAlertSoundMuted(): boolean {
  return useUiPreference("alert_sound_muted", resolveMuted);
}

export function writeAlertSoundMuted(muted: boolean): void {
  writeUiPreference("alert_sound_muted", muted, { userInitiated: true });
  notifyDesktopStateChanged();
}

let sharedAudioContext: AudioContext | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof globalThis === "undefined") return null;
  const Ctor =
    (globalThis as unknown as { AudioContext?: typeof AudioContext; webkitAudioContext?: typeof AudioContext })
      .AudioContext ?? (globalThis as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!sharedAudioContext) {
    try {
      sharedAudioContext = new Ctor();
    } catch (error) {
      log.debug("Web Audio context unavailable", { error: String(error) });
      return null;
    }
  }
  return sharedAudioContext;
}

/**
 * 零外部音频文件依赖的双音合成提示音（便携版友好：不读磁盘音频资源、不依赖系统音效注册表）。
 * 静音开启或运行环境不支持 Web Audio 时跳过。
 */
export function playAlertChime(): void {
  if (readAlertSoundMuted()) return;
  const ctx = getAudioContext();
  if (!ctx) return;
  try {
    if (ctx.state === "suspended") {
      void ctx.resume().catch((error: unknown) => {
        log.debug("AudioContext resume deferred by autoplay policy", { error: String(error) });
      });
    }
    const now = ctx.currentTime;
    const notes: ReadonlyArray<{ freq: number; offset: number; duration: number }> = [
      { freq: 587.33, offset: 0, duration: 0.11 },
      { freq: 880, offset: 0.1, duration: 0.16 },
    ];
    for (const note of notes) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(note.freq, now + note.offset);
      gain.gain.setValueAtTime(0.0001, now + note.offset);
      gain.gain.exponentialRampToValueAtTime(0.08, now + note.offset + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + note.offset + note.duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + note.offset);
      osc.stop(now + note.offset + note.duration + 0.01);
    }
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
