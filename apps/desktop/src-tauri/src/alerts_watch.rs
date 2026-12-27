use std::collections::HashSet;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde::Deserialize;
use tauri::{AppHandle, Emitter};
use tokio::sync::Notify;
use tokio_tungstenite::connect_async;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;

use crate::desktop_copy::{save_language_file, Language};
use crate::gateway::{GatewayConnection, GatewayManager};
use crate::notify::show_alert_toast;
use crate::sound::play_alert_chime;
use crate::tray::{refresh_tray, TraySnapshot, TraySummaryCopy, UnreadAlertBrief};

static ACTION_HTTP_CLIENT: OnceLock<Option<reqwest::Client>> = OnceLock::new();

fn shared_action_client() -> Option<&'static reqwest::Client> {
    ACTION_HTTP_CLIENT
        .get_or_init(|| {
            reqwest::Client::builder()
                .timeout(Duration::from_secs(3))
                .no_proxy()
                .build()
                .ok()
        })
        .as_ref()
}

#[derive(Deserialize, Clone)]
struct AlertRecord {
    alert_id: String,
    symbol: String,
    label: String,
    price_low: String,
    status: String,
    triggered_price: Option<String>,
}

#[derive(Deserialize)]
struct TraySummaryEnvelope {
    data: TraySummaryPayload,
}

#[derive(Deserialize)]
struct TraySummaryPayload {
    language: String,
    sound_muted: bool,
    armed_count: usize,
    unread_count: usize,
    #[serde(default)]
    offline_unread_ids: Vec<String>,
    latest_unread: Option<TrayUnreadAlertPayload>,
    tray_copy: TraySummaryCopy,
}

#[derive(Deserialize)]
struct TrayUnreadAlertPayload {
    alert_id: String,
    symbol: String,
    label: String,
    price: String,
}

#[derive(Deserialize)]
struct StreamEnvelope {
    #[serde(rename = "type")]
    event_type: Option<String>,
    status: Option<String>,
    alert: Option<AlertRecord>,
}

pub fn spawn_alert_watcher(
    app: AppHandle,
    gateway: Arc<GatewayManager>,
    tray_state: Arc<Mutex<TraySnapshot>>,
    refresh_notify: Arc<Notify>,
    data_dir: PathBuf,
) {
    let sync_app = app.clone();
    let sync_gateway = Arc::clone(&gateway);
    let sync_tray = Arc::clone(&tray_state);
    let sync_notify = Arc::clone(&refresh_notify);
    let reported_offline_ids: Arc<Mutex<HashSet<String>>> = Arc::new(Mutex::new(HashSet::new()));
    let sync_reported = Arc::clone(&reported_offline_ids);

    // 1) 状态与设防快照同步任务（启动首刷 + 离线越界汇总通知 + 按需即时刷新 + 15s 兜底对账）
    tauri::async_runtime::spawn(async move {
        let mut client: Option<reqwest::Client> = None;
        let mut persisted_language: Option<String> = None;
        loop {
            if client.is_none() {
                client = reqwest::Client::builder()
                    .timeout(Duration::from_secs(4))
                    .no_proxy()
                    .build()
                    .ok();
                if client.is_none() {
                    mark_tray_not_ready(&sync_app, &sync_tray);
                    tokio::select! {
                        _ = sync_notify.notified() => {}
                        _ = tokio::time::sleep(Duration::from_secs(2)) => {}
                    }
                    continue;
                }
            }
            if let Some(sync_conn) = sync_gateway.connection() {
                if let Some(sync_client) = client.as_ref() {
                    let (offline_ids, language) =
                        sync_snapshot(&sync_app, sync_client, &sync_conn, &sync_tray).await;
                    if let Some(code) = language {
                        let normalized = Language::from_code(&code).code().to_string();
                        if persisted_language.as_deref() != Some(normalized.as_str())
                            && save_language_file(&data_dir, Language::from_code(&normalized))
                                .is_ok()
                        {
                            persisted_language = Some(normalized);
                        }
                    }
                    let unreported_count = match offline_ids {
                        Some(ids) => sync_reported
                            .lock()
                            .map(|mut seen| update_reported_offline_ids(&mut seen, &ids))
                            .unwrap_or(ids.len()),
                        None => 0,
                    };
                    if unreported_count > 0 {
                        let snapshot = sync_tray
                            .lock()
                            .map(|guard| guard.clone())
                            .unwrap_or_default();
                        if !snapshot.sound_muted {
                            play_alert_chime();
                        }
                        let (title, body) = snapshot.offline_summary_notification(unreported_count);
                        show_alert_toast(&sync_app, &title, &body, None, None, true);
                    }
                }
            } else {
                mark_tray_not_ready(&sync_app, &sync_tray);
            }

            tokio::select! {
                _ = sync_notify.notified() => {}
                _ = tokio::time::sleep(Duration::from_secs(15)) => {}
            }
        }
    });

    // 2) 本机提醒事件 WebSocket 旁路监听任务（隐藏到托盘后依然 100% 实时接收 alert_triggered）
    tauri::async_runtime::spawn(async move {
        loop {
            let Some(conn) = gateway.connection() else {
                update_stream_connected(&app, &tray_state, false);
                tokio::time::sleep(Duration::from_secs(2)).await;
                continue;
            };
            let ws_url = format!("ws://127.0.0.1:{}/api/v1/alerts/stream", conn.port);
            let proto = format!("prophex-v1, {}", conn.token);
            let Ok(mut req) = ws_url.as_str().into_client_request() else {
                tokio::time::sleep(Duration::from_secs(3)).await;
                continue;
            };
            if let Ok(proto_val) = proto.parse() {
                req.headers_mut()
                    .insert("Sec-WebSocket-Protocol", proto_val);
            }

            match connect_async(req).await {
                Ok((ws_stream, _)) => {
                    let (mut write, mut read) = ws_stream.split();
                    loop {
                        match tokio::time::timeout(Duration::from_secs(60), read.next()).await {
                            Ok(Some(Ok(Message::Text(payload)))) => {
                                let Ok(envelope) =
                                    serde_json::from_str::<StreamEnvelope>(payload.as_str())
                                else {
                                    continue;
                                };
                                match envelope.event_type.as_deref() {
                                    Some("connection") => {
                                        let connected =
                                            envelope.status.as_deref() == Some("connected");
                                        update_stream_connected(&app, &tray_state, connected);
                                    }
                                    Some("alert_triggered") => {
                                        if let Some(alert) = envelope.alert {
                                            let already_reported =
                                                if alert.status == "triggered_offline" {
                                                    reported_offline_ids
                                                        .lock()
                                                        .map(|mut seen| {
                                                            !seen.insert(alert.alert_id.clone())
                                                        })
                                                        .unwrap_or(false)
                                                } else {
                                                    false
                                                };
                                            if !already_reported {
                                                handle_live_alert_triggered(
                                                    &app,
                                                    &tray_state,
                                                    alert,
                                                );
                                            }
                                            refresh_notify.notify_one();
                                        }
                                    }
                                    _ => {}
                                }
                            }
                            Ok(Some(Ok(Message::Ping(data)))) => {
                                if write.send(Message::Pong(data)).await.is_err() {
                                    break;
                                }
                            }
                            Ok(Some(Ok(Message::Close(_)))) | Ok(None) => break,
                            Ok(Some(Ok(_))) => continue,
                            Ok(Some(Err(_))) | Err(_) => break,
                        }
                    }
                    update_stream_connected(&app, &tray_state, false);
                }
                Err(_) => {
                    update_stream_connected(&app, &tray_state, false);
                }
            }
            tokio::time::sleep(Duration::from_secs(2)).await;
        }
    });
}

fn update_reported_offline_ids(seen: &mut HashSet<String>, current_ids: &[String]) -> usize {
    let current: HashSet<&String> = current_ids.iter().collect();
    seen.retain(|id| current.contains(id));
    let mut count = 0usize;
    for id in current_ids {
        if seen.insert(id.clone()) {
            count += 1;
        }
    }
    count
}

fn apply_tray_summary_to_snapshot(guard: &mut TraySnapshot, summary: &TraySummaryPayload) {
    guard.language = summary.language.clone();
    guard.sound_muted = summary.sound_muted;
    guard.armed_count = summary.armed_count;
    guard.unread_count = summary.unread_count;
    guard.latest_unread = summary.latest_unread.as_ref().map(|item| UnreadAlertBrief {
        alert_id: item.alert_id.clone(),
        symbol: item.symbol.clone(),
        label: item.label.clone(),
        price: item.price.clone(),
    });
    guard.copy = Some(summary.tray_copy.clone());
}

async fn sync_snapshot(
    app: &AppHandle,
    client: &reqwest::Client,
    conn: &GatewayConnection,
    tray_state: &Arc<Mutex<TraySnapshot>>,
) -> (Option<Vec<String>>, Option<String>) {
    let Some(payload) = fetch_tray_summary(client, conn).await else {
        mark_tray_not_ready(app, tray_state);
        return (None, None);
    };

    let language = Some(payload.language.clone());
    let (updated_snapshot, offline_ids) = {
        let Ok(mut guard) = tray_state.lock() else {
            return (None, None);
        };
        let prev = guard.clone();
        guard.ready = true;
        apply_tray_summary_to_snapshot(&mut guard, &payload);
        let updated = if *guard != prev {
            Some(guard.clone())
        } else {
            None
        };
        (updated, payload.offline_unread_ids)
    };

    if let Some(snap) = updated_snapshot {
        refresh_tray(app, &snap);
    }
    (Some(offline_ids), language)
}

fn mark_tray_not_ready(app: &AppHandle, tray_state: &Arc<Mutex<TraySnapshot>>) {
    let next = {
        let Ok(mut guard) = tray_state.lock() else {
            return;
        };
        if !guard.ready
            && !guard.stream_connected
            && guard.copy.is_none()
            && guard.latest_unread.is_none()
            && guard.unread_count == 0
        {
            return;
        }
        guard.mark_not_ready();
        guard.clone()
    };
    refresh_tray(app, &next);
}

fn update_stream_connected(
    app: &AppHandle,
    tray_state: &Arc<Mutex<TraySnapshot>>,
    connected: bool,
) {
    let next = {
        let Ok(mut guard) = tray_state.lock() else {
            return;
        };
        if guard.stream_connected == connected {
            return;
        }
        guard.stream_connected = connected;
        guard.clone()
    };
    refresh_tray(app, &next);
}

fn handle_live_alert_triggered(
    app: &AppHandle,
    tray_state: &Arc<Mutex<TraySnapshot>>,
    alert: AlertRecord,
) {
    let price = alert
        .triggered_price
        .clone()
        .unwrap_or_else(|| alert.price_low.clone());

    let next_snap = {
        let Ok(mut guard) = tray_state.lock() else {
            return;
        };
        guard.unread_count = guard.unread_count.saturating_add(1);
        guard.armed_count = guard.armed_count.saturating_sub(1);
        guard.latest_unread = Some(UnreadAlertBrief {
            alert_id: alert.alert_id.clone(),
            symbol: alert.symbol.clone(),
            label: alert.label.clone(),
            price: price.clone(),
        });
        guard.clone()
    };
    refresh_tray(app, &next_snap);

    if !next_snap.sound_muted {
        play_alert_chime();
    }

    let offline = alert.status == "triggered_offline";
    let (title, body) = next_snap.alert_notification(&alert.symbol, &alert.label, &price, offline);

    show_alert_toast(
        app,
        &title,
        &body,
        Some(alert.symbol),
        Some(alert.alert_id),
        true,
    );
}

pub fn toggle_sound_muted(
    app: AppHandle,
    conn: GatewayConnection,
    tray_state: Arc<Mutex<TraySnapshot>>,
    refresh_notify: Arc<Notify>,
) {
    let (next_muted, snap) = {
        let Ok(mut guard) = tray_state.lock() else {
            return;
        };
        guard.sound_muted = !guard.sound_muted;
        (guard.sound_muted, guard.clone())
    };
    refresh_tray(&app, &snap);

    tauri::async_runtime::spawn(async move {
        let saved = if let Some(client) = shared_action_client() {
            client
                .put(format!(
                    "{}/api/v1/ui-preferences/alert_sound_muted",
                    conn.base_url
                ))
                .header("X-Prophex-Token", &conn.token)
                .json(&serde_json::json!({ "payload": next_muted }))
                .send()
                .await
                .map(|r| r.status().is_success())
                .unwrap_or(false)
        } else {
            false
        };
        if saved {
            let _ = app.emit("prophex://sound-muted-changed", next_muted);
        } else if let Ok(mut guard) = tray_state.lock() {
            guard.sound_muted = !next_muted;
            let reverted = guard.clone();
            drop(guard);
            refresh_tray(&app, &reverted);
        }
        refresh_notify.notify_one();
    });
}

pub fn acknowledge_all_alerts(
    app: AppHandle,
    conn: GatewayConnection,
    refresh_notify: Arc<Notify>,
) {
    tauri::async_runtime::spawn(async move {
        let ok = if let Some(client) = shared_action_client() {
            client
                .post(format!("{}/api/v1/alerts/acknowledge-all", conn.base_url))
                .header("X-Prophex-Token", &conn.token)
                .send()
                .await
                .map(|r| r.status().is_success())
                .unwrap_or(false)
        } else {
            false
        };
        if ok {
            let _ = app.emit("prophex://alerts-changed", true);
        }
        refresh_notify.notify_one();
    });
}

async fn fetch_tray_summary(
    client: &reqwest::Client,
    conn: &GatewayConnection,
) -> Option<TraySummaryPayload> {
    let resp = client
        .get(format!("{}/api/v1/system/tray-summary", conn.base_url))
        .header("X-Prophex-Token", &conn.token)
        .send()
        .await
        .ok()?;
    if !resp.status().is_success() {
        return None;
    }
    resp.json::<TraySummaryEnvelope>()
        .await
        .ok()
        .map(|r| r.data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::desktop_copy::{format_template, text};
    use crate::tray::{TraySummaryMenuCopy, TraySummaryNotificationCopy};

    fn summary_copy(language: Language) -> TraySummaryCopy {
        TraySummaryCopy {
            tooltip_starting: text(language, "tray.tooltip.starting").to_string(),
            tooltip_idle: text(language, "tray.tooltip.idle").to_string(),
            tooltip_unread: text(language, "tray.tooltip.unread").to_string(),
            tooltip_armed: text(language, "tray.tooltip.armed").to_string(),
            status_starting: text(language, "tray.status.starting").to_string(),
            status_unread: text(language, "tray.status.unread").to_string(),
            status_no_armed: text(language, "tray.status.no_armed").to_string(),
            status_monitoring: text(language, "tray.status.monitoring").to_string(),
            status_waiting: text(language, "tray.status.waiting").to_string(),
            menu: TraySummaryMenuCopy {
                open: text(language, "tray.menu.open").to_string(),
                sound_on: text(language, "tray.menu.sound_on").to_string(),
                sound_off: text(language, "tray.menu.sound_off").to_string(),
                open_data: text(language, "tray.menu.open_data").to_string(),
                quit: text(language, "tray.menu.quit").to_string(),
                latest: text(language, "tray.menu.latest").to_string(),
                ack_all: text(language, "tray.menu.ack_all").to_string(),
            },
            notifications: TraySummaryNotificationCopy {
                alert_title: text(language, "notification.alert.title").to_string(),
                alert_offline_title: text(language, "notification.alert_offline.title").to_string(),
                alert_body: text(language, "notification.alert.body").to_string(),
                offline_title: text(language, "notification.offline.title").to_string(),
                offline_body: text(language, "notification.offline.body").to_string(),
                tray_title: text(language, "notification.tray.title").to_string(),
                tray_body: text(language, "notification.tray.body").to_string(),
                watchdog_title: text(language, "notification.watchdog.title").to_string(),
                watchdog_body: text(language, "notification.watchdog.body").to_string(),
            },
        }
    }

    fn sample_alert(id: &str, status: &str) -> AlertRecord {
        AlertRecord {
            alert_id: id.to_string(),
            symbol: "BTCUSDT".to_string(),
            label: "Resistance".to_string(),
            price_low: "90000".to_string(),
            status: status.to_string(),
            triggered_price: Some("90123.5".to_string()),
        }
    }

    #[test]
    fn alert_notifications_format_generated_templates_per_language() {
        for language in [Language::ZhCn, Language::EnUs] {
            let snap = TraySnapshot {
                language: language.code().to_string(),
                ready: true,
                ..TraySnapshot::default()
            };
            let live = sample_alert("a1", "triggered");
            let (title, body) =
                snap.alert_notification(&live.symbol, &live.label, "90123.5", false);
            assert_eq!(
                title,
                format_template(
                    text(language, "notification.alert.title"),
                    &[("symbol", live.symbol.clone())]
                )
            );
            assert_eq!(
                body,
                format_template(
                    text(language, "notification.alert.body"),
                    &[
                        ("label", live.label.clone()),
                        ("price", "90123.5".to_string())
                    ]
                )
            );
            let offline_title = snap
                .alert_notification(&live.symbol, &live.label, "90000", true)
                .0;
            assert_eq!(
                offline_title,
                format_template(
                    text(language, "notification.alert_offline.title"),
                    &[("symbol", live.symbol.clone())]
                )
            );
        }
    }

    #[test]
    fn offline_dedupe_prunes_ids_after_ack_or_rearm() {
        let mut seen = HashSet::new();
        assert_eq!(
            update_reported_offline_ids(&mut seen, &["a1".to_string()]),
            1
        );
        assert_eq!(
            update_reported_offline_ids(&mut seen, &["a1".to_string()]),
            0
        );
        assert_eq!(update_reported_offline_ids(&mut seen, &[]), 0);
        assert_eq!(
            update_reported_offline_ids(&mut seen, &["a1".to_string()]),
            1
        );
    }

    #[test]
    fn apply_tray_summary_to_snapshot_updates_all_fields() {
        let mut snap = TraySnapshot::default();
        let payload = TraySummaryPayload {
            language: "en-US".to_string(),
            sound_muted: true,
            armed_count: 2,
            unread_count: 3,
            offline_unread_ids: vec!["new_off".to_string()],
            latest_unread: Some(TrayUnreadAlertPayload {
                alert_id: "new_off".to_string(),
                symbol: "BTCUSDT".to_string(),
                label: "Resistance".to_string(),
                price: "90123.5".to_string(),
            }),
            tray_copy: summary_copy(Language::EnUs),
        };
        apply_tray_summary_to_snapshot(&mut snap, &payload);
        assert_eq!(snap.language(), Language::EnUs);
        assert!(snap.sound_muted);
        assert_eq!(snap.armed_count, 2);
        assert_eq!(snap.unread_count, 3);
        assert_eq!(snap.copy, Some(payload.tray_copy));
        let latest = snap
            .latest_unread
            .expect("latest unread should be populated");
        assert_eq!(latest.alert_id, "new_off");
        assert_eq!(latest.price, "90123.5");
    }
}
