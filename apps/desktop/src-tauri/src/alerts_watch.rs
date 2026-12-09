use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde::Deserialize;
use tauri::{AppHandle, Emitter};
use tokio::sync::Notify;
use tokio_tungstenite::connect_async;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::Message;

use crate::gateway::{GatewayConnection, GatewayManager};
use crate::notify::show_alert_toast;
use crate::sound::play_alert_chime;
use crate::tray::{refresh_tray, TraySnapshot, UnreadAlertBrief};

#[derive(Deserialize)]
struct AlertsListResponse {
    items: Vec<AlertRecord>,
}

#[derive(Deserialize, Clone)]
struct AlertRecord {
    alert_id: String,
    symbol: String,
    label: String,
    price_low: String,
    status: String,
    acknowledged: bool,
    triggered_price: Option<String>,
    updated_at: String,
}

#[derive(Deserialize)]
struct UiPreferencesListResponse {
    items: Vec<UiPreferenceRecord>,
}

#[derive(Deserialize)]
struct UiPreferenceRecord {
    key: String,
    payload: serde_json::Value,
}

#[derive(Deserialize)]
struct SettingsEnvelope {
    data: SettingsBody,
}

#[derive(Deserialize)]
struct SettingsBody {
    system: Option<SystemSettingsBody>,
}

#[derive(Deserialize)]
struct SystemSettingsBody {
    language: Option<String>,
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
) {
    let sync_app = app.clone();
    let sync_gateway = Arc::clone(&gateway);
    let sync_tray = Arc::clone(&tray_state);
    let sync_notify = Arc::clone(&refresh_notify);

    // 1) 状态与设防快照同步任务（启动首刷 + 离线越界汇总通知 + 按需即时刷新 + 15s 兜底对账）
    tauri::async_runtime::spawn(async move {
        let client = match reqwest::Client::builder()
            .timeout(Duration::from_secs(4))
            .no_proxy()
            .build()
        {
            Ok(c) => c,
            Err(_) => return,
        };
        let mut offline_reported = false;
        loop {
            if let Some(sync_conn) = sync_gateway.connection() {
                let offline_unread =
                    sync_snapshot(&sync_app, &client, &sync_conn, &sync_tray).await;
                if !offline_reported && offline_unread > 0 {
                    offline_reported = true;
                    let (en, muted) = sync_tray
                        .lock()
                        .map(|g| (g.is_english(), g.sound_muted))
                        .unwrap_or((false, false));
                    let title = if en {
                        "Prophex · Offline alerts crossed"
                    } else {
                        "Prophex · 离线期间提醒已越界"
                    };
                    let body = if en {
                        format!(
                            "{offline_unread} armed price alert(s) crossed while Prophex was closed."
                        )
                    } else {
                        format!(
                            "离线期间已有 {offline_unread} 条已设防触价提醒越界，点击查看详情。"
                        )
                    };
                    if !muted {
                        play_alert_chime();
                    }
                    show_alert_toast(&sync_app, title, &body, None, None, true);
                }
            }

            tokio::select! {
                _ = sync_notify.notified() => {}
                _ = tokio::time::sleep(Duration::from_secs(15)) => {}
            }
        }
    });

    // 2) 本机行情流 WebSocket 旁路监听任务（隐藏到托盘后依然 100% 实时接收 alert_triggered）
    tauri::async_runtime::spawn(async move {
        loop {
            let Some(conn) = gateway.connection() else {
                update_stream_connected(&app, &tray_state, false);
                tokio::time::sleep(Duration::from_secs(2)).await;
                continue;
            };
            let ws_url = format!("ws://127.0.0.1:{}/api/v1/market/stream", conn.port);
            let origin = format!("http://127.0.0.1:{}", conn.port);
            let proto = format!("prophex-v1, {}", conn.token);
            let Ok(mut req) = ws_url.as_str().into_client_request() else {
                tokio::time::sleep(Duration::from_secs(3)).await;
                continue;
            };
            if let (Ok(origin_val), Ok(proto_val)) = (origin.parse(), proto.parse()) {
                req.headers_mut().insert("Origin", origin_val);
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
                                            handle_live_alert_triggered(&app, &tray_state, alert);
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

fn apply_alerts_to_snapshot(guard: &mut TraySnapshot, items: &[AlertRecord]) -> usize {
    let armed = items.iter().filter(|a| a.status == "armed").count();
    let mut unread_items: Vec<&AlertRecord> = items
        .iter()
        .filter(|a| (a.status == "triggered" || a.status == "triggered_offline") && !a.acknowledged)
        .collect();
    unread_items.sort_by(|a, b| b.updated_at.cmp(&a.updated_at));
    let offline_unread = unread_items
        .iter()
        .filter(|a| a.status == "triggered_offline")
        .count();
    guard.armed_count = armed;
    guard.unread_count = unread_items.len();
    guard.latest_unread = unread_items.first().map(|item| UnreadAlertBrief {
        alert_id: item.alert_id.clone(),
        symbol: item.symbol.clone(),
        label: item.label.clone(),
        price: item
            .triggered_price
            .clone()
            .unwrap_or_else(|| item.price_low.clone()),
    });
    offline_unread
}

async fn sync_snapshot(
    app: &AppHandle,
    client: &reqwest::Client,
    conn: &GatewayConnection,
    tray_state: &Arc<Mutex<TraySnapshot>>,
) -> usize {
    let alerts = fetch_alerts(client, conn).await;
    let prefs = fetch_ui_preferences(client, conn).await;
    let language = fetch_language(client, conn).await;

    let mut offline_unread = 0usize;
    let updated_snapshot = {
        let Ok(mut guard) = tray_state.lock() else {
            return 0;
        };
        let prev = guard.clone();
        guard.ready = true;
        if let Some(lang) = language {
            guard.language = lang;
        }
        if let Some(muted) = prefs {
            guard.sound_muted = muted;
        }
        if let Some(items) = alerts {
            offline_unread = apply_alerts_to_snapshot(&mut guard, &items);
        }
        if *guard != prev {
            Some(guard.clone())
        } else {
            None
        }
    };

    if let Some(snap) = updated_snapshot {
        refresh_tray(app, &snap);
    }
    offline_unread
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

fn format_alert_toast(alert: &AlertRecord, en: bool) -> (String, String) {
    let price = alert
        .triggered_price
        .as_deref()
        .unwrap_or(alert.price_low.as_str());
    let is_offline = alert.status == "triggered_offline";
    let title = if en {
        if is_offline {
            format!("Prophex · {} Crossed offline", alert.symbol)
        } else {
            format!("Prophex · {} Price alert", alert.symbol)
        }
    } else if is_offline {
        format!("Prophex · {} 离线已越界", alert.symbol)
    } else {
        format!("Prophex · {} 触价提醒", alert.symbol)
    };
    let body = if en {
        format!("{} ({})", alert.label, price)
    } else {
        format!("{}（{}）", alert.label, price)
    };
    (title, body)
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

    let (en, muted, next_snap) = {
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
        (guard.is_english(), guard.sound_muted, guard.clone())
    };
    refresh_tray(app, &next_snap);

    if !muted {
        play_alert_chime();
    }

    let (title, body) = format_alert_toast(&alert, en);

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
        if let Ok(client) = reqwest::Client::builder()
            .timeout(Duration::from_secs(3))
            .no_proxy()
            .build()
        {
            let _ = client
                .put(format!(
                    "{}/api/v1/ui-preferences/alert_sound_muted",
                    conn.base_url
                ))
                .header("X-Prophex-Token", &conn.token)
                .json(&serde_json::json!({ "payload": next_muted }))
                .send()
                .await;
        }
        let _ = app.emit("prophex://sound-muted-changed", next_muted);
        refresh_notify.notify_one();
    });
}

pub fn acknowledge_all_alerts(
    app: AppHandle,
    conn: GatewayConnection,
    refresh_notify: Arc<Notify>,
) {
    tauri::async_runtime::spawn(async move {
        if let Ok(client) = reqwest::Client::builder()
            .timeout(Duration::from_secs(3))
            .no_proxy()
            .build()
        {
            let _ = client
                .post(format!("{}/api/v1/alerts/acknowledge-all", conn.base_url))
                .header("X-Prophex-Token", &conn.token)
                .send()
                .await;
        }
        let _ = app.emit("prophex://alerts-changed", true);
        refresh_notify.notify_one();
    });
}

async fn fetch_alerts(
    client: &reqwest::Client,
    conn: &GatewayConnection,
) -> Option<Vec<AlertRecord>> {
    let resp = client
        .get(format!("{}/api/v1/alerts", conn.base_url))
        .header("X-Prophex-Token", &conn.token)
        .send()
        .await
        .ok()?;
    if !resp.status().is_success() {
        return None;
    }
    resp.json::<AlertsListResponse>().await.ok().map(|r| r.items)
}

async fn fetch_ui_preferences(
    client: &reqwest::Client,
    conn: &GatewayConnection,
) -> Option<bool> {
    let resp = client
        .get(format!("{}/api/v1/ui-preferences", conn.base_url))
        .header("X-Prophex-Token", &conn.token)
        .send()
        .await
        .ok()?;
    if !resp.status().is_success() {
        return None;
    }
    let body = resp.json::<UiPreferencesListResponse>().await.ok()?;
    for item in body.items {
        if item.key == "alert_sound_muted" {
            return Some(item.payload.as_bool().unwrap_or(false));
        }
    }
    Some(false)
}

async fn fetch_language(client: &reqwest::Client, conn: &GatewayConnection) -> Option<String> {
    let resp = client
        .get(format!("{}/api/v1/settings", conn.base_url))
        .header("X-Prophex-Token", &conn.token)
        .send()
        .await
        .ok()?;
    if !resp.status().is_success() {
        return None;
    }
    let body = resp.json::<SettingsEnvelope>().await.ok()?;
    body.data.system.and_then(|s| s.language)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_alert(id: &str, status: &str, acknowledged: bool, updated_at: &str) -> AlertRecord {
        AlertRecord {
            alert_id: id.to_string(),
            symbol: "BTCUSDT".to_string(),
            label: "Resistance".to_string(),
            price_low: "90000".to_string(),
            status: status.to_string(),
            acknowledged,
            triggered_price: Some("90123.5".to_string()),
            updated_at: updated_at.to_string(),
        }
    }

    #[test]
    fn format_alert_toast_uses_ascii_parens_in_english_and_cjk_in_chinese() {
        let live = sample_alert("a1", "triggered", false, "2026-06-01T10:00:00Z");
        let (en_title, en_body) = format_alert_toast(&live, true);
        assert_eq!(en_title, "Prophex · BTCUSDT Price alert");
        assert_eq!(en_body, "Resistance (90123.5)");

        let (zh_title, zh_body) = format_alert_toast(&live, false);
        assert_eq!(zh_title, "Prophex · BTCUSDT 触价提醒");
        assert_eq!(zh_body, "Resistance（90123.5）");

        let mut offline = sample_alert("a2", "triggered_offline", false, "2026-06-01T10:05:00Z");
        offline.triggered_price = None;
        let (off_title, off_body) = format_alert_toast(&offline, true);
        assert_eq!(off_title, "Prophex · BTCUSDT Crossed offline");
        assert_eq!(off_body, "Resistance (90000)");
    }

    #[test]
    fn apply_alerts_to_snapshot_tracks_armed_unread_offline_and_latest() {
        let mut snap = TraySnapshot::default();
        let items = vec![
            sample_alert("armed1", "armed", false, "2026-06-01T08:00:00Z"),
            sample_alert("old_trig", "triggered", false, "2026-06-01T09:00:00Z"),
            sample_alert("ack_trig", "triggered", true, "2026-06-01T11:00:00Z"),
            sample_alert("new_off", "triggered_offline", false, "2026-06-01T10:00:00Z"),
        ];
        let offline_unread = apply_alerts_to_snapshot(&mut snap, &items);
        assert_eq!(snap.armed_count, 1);
        assert_eq!(snap.unread_count, 2);
        assert_eq!(offline_unread, 1);
        let latest = snap.latest_unread.expect("latest unread should be populated");
        assert_eq!(latest.alert_id, "new_off");
        assert_eq!(latest.price, "90123.5");
    }
}
