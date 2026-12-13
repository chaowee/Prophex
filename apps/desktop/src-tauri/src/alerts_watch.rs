use std::collections::HashSet;
use std::sync::{Arc, Mutex, OnceLock};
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
) {
    let sync_app = app.clone();
    let sync_gateway = Arc::clone(&gateway);
    let sync_tray = Arc::clone(&tray_state);
    let sync_notify = Arc::clone(&refresh_notify);
    let reported_offline_ids: Arc<Mutex<HashSet<String>>> = Arc::new(Mutex::new(HashSet::new()));
    let sync_reported = Arc::clone(&reported_offline_ids);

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
        loop {
            if let Some(sync_conn) = sync_gateway.connection() {
                let offline_ids =
                    sync_snapshot(&sync_app, &client, &sync_conn, &sync_tray).await;
                let unreported_count = if let Ok(mut seen) = sync_reported.lock() {
                    let mut count = 0usize;
                    for id in offline_ids {
                        if seen.insert(id) {
                            count += 1;
                        }
                    }
                    count
                } else {
                    offline_ids.len()
                };
                if unreported_count > 0 {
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
                            "{unreported_count} armed price alert(s) crossed while Prophex was closed."
                        )
                    } else {
                        format!(
                            "离线期间已有 {unreported_count} 条已设防触价提醒越界，点击查看详情。"
                        )
                    };
                    if !muted {
                        play_alert_chime();
                    }
                    show_alert_toast(&sync_app, title, &body, None, None, true);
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
                                            let already_reported = if alert.status == "triggered_offline" {
                                                reported_offline_ids
                                                    .lock()
                                                    .map(|mut seen| !seen.insert(alert.alert_id.clone()))
                                                    .unwrap_or(false)
                                            } else {
                                                false
                                            };
                                            if !already_reported {
                                                handle_live_alert_triggered(&app, &tray_state, alert);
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
}

async fn sync_snapshot(
    app: &AppHandle,
    client: &reqwest::Client,
    conn: &GatewayConnection,
    tray_state: &Arc<Mutex<TraySnapshot>>,
) -> Vec<String> {
    let summary = fetch_tray_summary(client, conn).await;

    let mut offline_ids = Vec::new();
    let updated_snapshot = {
        let Ok(mut guard) = tray_state.lock() else {
            return offline_ids;
        };
        let prev = guard.clone();
        if let Some(payload) = summary {
            guard.ready = true;
            apply_tray_summary_to_snapshot(&mut guard, &payload);
            offline_ids = payload.offline_unread_ids;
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
    offline_ids
}

fn mark_tray_not_ready(app: &AppHandle, tray_state: &Arc<Mutex<TraySnapshot>>) {
    let next = {
        let Ok(mut guard) = tray_state.lock() else {
            return;
        };
        if !guard.ready && !guard.stream_connected {
            return;
        }
        guard.ready = false;
        guard.stream_connected = false;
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
    resp.json::<TraySummaryEnvelope>().await.ok().map(|r| r.data)
}

#[cfg(test)]
mod tests {
    use super::*;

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
    fn format_alert_toast_uses_ascii_parens_in_english_and_cjk_in_chinese() {
        let live = sample_alert("a1", "triggered");
        let (en_title, en_body) = format_alert_toast(&live, true);
        assert_eq!(en_title, "Prophex · BTCUSDT Price alert");
        assert_eq!(en_body, "Resistance (90123.5)");

        let (zh_title, zh_body) = format_alert_toast(&live, false);
        assert_eq!(zh_title, "Prophex · BTCUSDT 触价提醒");
        assert_eq!(zh_body, "Resistance（90123.5）");

        let mut offline = sample_alert("a2", "triggered_offline");
        offline.triggered_price = None;
        let (off_title, off_body) = format_alert_toast(&offline, true);
        assert_eq!(off_title, "Prophex · BTCUSDT Crossed offline");
        assert_eq!(off_body, "Resistance (90000)");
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
        };
        apply_tray_summary_to_snapshot(&mut snap, &payload);
        assert!(snap.is_english());
        assert!(snap.sound_muted);
        assert_eq!(snap.armed_count, 2);
        assert_eq!(snap.unread_count, 3);
        let latest = snap.latest_unread.expect("latest unread should be populated");
        assert_eq!(latest.alert_id, "new_off");
        assert_eq!(latest.price, "90123.5");
    }
}
