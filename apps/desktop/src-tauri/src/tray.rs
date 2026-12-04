use std::sync::{Arc, Mutex};

use tauri::image::Image;
use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Wry};

use crate::notify::{bring_main_window_to_front, FocusAlertPayload};

pub const TRAY_ID: &str = "main-tray";

const NORMAL_ICON_BYTES: &[u8] = include_bytes!("../icons/tray-normal.png");
const ALERT_ICON_BYTES: &[u8] = include_bytes!("../icons/tray-alert.png");

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct UnreadAlertBrief {
    pub alert_id: String,
    pub symbol: String,
    pub label: String,
    pub price: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TraySnapshot {
    pub language: String,
    pub ready: bool,
    pub stream_connected: bool,
    pub armed_count: usize,
    pub unread_count: usize,
    pub sound_muted: bool,
    pub latest_unread: Option<UnreadAlertBrief>,
}

impl Default for TraySnapshot {
    fn default() -> Self {
        Self {
            language: "zh-CN".to_string(),
            ready: false,
            stream_connected: false,
            armed_count: 0,
            unread_count: 0,
            sound_muted: false,
            latest_unread: None,
        }
    }
}

impl TraySnapshot {
    pub fn is_english(&self) -> bool {
        self.language.eq_ignore_ascii_case("en-US")
    }

    pub fn tooltip_text(&self) -> String {
        if !self.ready {
            return if self.is_english() {
                "Prophex — Starting…".to_string()
            } else {
                "Prophex — 启动中…".to_string()
            };
        }
        if self.unread_count > 0 {
            return if self.is_english() {
                format!(
                    "Prophex — {} triggered ({} armed)",
                    self.unread_count, self.armed_count
                )
            } else {
                format!(
                    "Prophex — {} 条提醒已触发（{} 条已设防）",
                    self.unread_count, self.armed_count
                )
            };
        }
        if self.armed_count > 0 {
            return if self.is_english() {
                format!("Prophex — Monitoring {} armed alerts", self.armed_count)
            } else {
                format!("Prophex — 监控 {} 条已设防提醒", self.armed_count)
            };
        }
        "Prophex".to_string()
    }

    fn status_line(&self) -> String {
        let en = self.is_english();
        if !self.ready {
            return if en {
                "Starting local engine…".to_string()
            } else {
                "本地引擎启动中…".to_string()
            };
        }
        if self.unread_count > 0 {
            return if en {
                format!(
                    "{} unread triggered · {} armed",
                    self.unread_count, self.armed_count
                )
            } else {
                format!(
                    "未读触发 {} 条 · 已设防 {} 条",
                    self.unread_count, self.armed_count
                )
            };
        }
        if self.armed_count == 0 {
            return if en {
                "No armed price alerts".to_string()
            } else {
                "暂无已设防提醒".to_string()
            };
        }
        if self.stream_connected {
            if en {
                format!("Monitoring · {} armed", self.armed_count)
            } else {
                format!("监控中 · 已设防 {} 条", self.armed_count)
            }
        } else if en {
            format!("Waiting for live feed · {} armed", self.armed_count)
        } else {
            format!("待行情恢复 · 已设防 {} 条", self.armed_count)
        }
    }
}

pub fn build_tray_menu(app: &AppHandle, snap: &TraySnapshot) -> tauri::Result<Menu<Wry>> {
    let en = snap.is_english();
    let open_item = MenuItemBuilder::with_id("open", if en { "Open Prophex" } else { "打开 Prophex" })
        .build(app)?;
    let status_item = MenuItemBuilder::with_id("status", snap.status_line())
        .enabled(false)
        .build(app)?;
    let mute_label = if en {
        if snap.sound_muted {
            "Alert sound: Muted"
        } else {
            "Alert sound: On"
        }
    } else if snap.sound_muted {
        "提醒提示音：已静音"
    } else {
        "提醒提示音：开启"
    };
    let mute_item = MenuItemBuilder::with_id("toggle_mute", mute_label)
        .enabled(snap.ready)
        .build(app)?;
    let data_item = MenuItemBuilder::with_id(
        "open_data",
        if en { "Open data folder" } else { "打开数据目录" },
    )
    .build(app)?;
    let quit_item = MenuItemBuilder::with_id("quit", if en { "Quit Prophex" } else { "退出 Prophex" })
        .build(app)?;

    let mut builder = MenuBuilder::new(app)
        .items(&[&open_item])
        .separator()
        .items(&[&status_item]);

    if let Some(latest) = &snap.latest_unread {
        let latest_label = if en {
            format!("View latest ({} · {})", latest.symbol, latest.price)
        } else {
            format!("查看最近触发（{} · {}）", latest.symbol, latest.price)
        };
        let latest_item = MenuItemBuilder::with_id("open_latest", latest_label).build(app)?;
        let ack_item = MenuItemBuilder::with_id(
            "ack_all",
            if en { "Mark all as read" } else { "全部标为已读" },
        )
        .build(app)?;
        builder = builder.items(&[&latest_item, &ack_item]);
    }

    builder
        .items(&[&mute_item])
        .separator()
        .items(&[&data_item, &quit_item])
        .build()
}

pub fn init_tray(
    app: &AppHandle,
    tray_state: Arc<Mutex<TraySnapshot>>,
    on_toggle_mute: Arc<dyn Fn() + Send + Sync>,
    on_ack_all: Arc<dyn Fn() + Send + Sync>,
    on_open_data: Arc<dyn Fn() + Send + Sync>,
    on_quit: Arc<dyn Fn() + Send + Sync>,
) -> tauri::Result<()> {
    let initial = tray_state
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default();
    let menu = build_tray_menu(app, &initial)?;
    let icon = Image::from_bytes(NORMAL_ICON_BYTES)?;

    let click_state = Arc::clone(&tray_state);
    TrayIconBuilder::with_id(TRAY_ID)
        .icon(icon)
        .tooltip(initial.tooltip_text())
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_tray_icon_event(|tray, event| match event {
            TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            }
            | TrayIconEvent::DoubleClick {
                button: MouseButton::Left,
                ..
            } => {
                bring_main_window_to_front(tray.app_handle());
            }
            _ => {}
        })
        .on_menu_event(move |app_handle, event| match event.id().as_ref() {
            "open" => {
                bring_main_window_to_front(app_handle);
            }
            "open_latest" => {
                bring_main_window_to_front(app_handle);
                let latest = click_state
                    .lock()
                    .ok()
                    .and_then(|g| g.latest_unread.clone());
                if let Some(item) = latest {
                    let _ = app_handle.emit(
                        "prophex://focus-alert",
                        FocusAlertPayload {
                            symbol: Some(item.symbol),
                            alert_id: Some(item.alert_id),
                            open_popover: true,
                        },
                    );
                }
            }
            "ack_all" => {
                on_ack_all();
            }
            "toggle_mute" => {
                on_toggle_mute();
            }
            "open_data" => {
                on_open_data();
            }
            "quit" => {
                on_quit();
            }
            _ => {}
        })
        .build(app)?;

    Ok(())
}

pub fn refresh_tray(app: &AppHandle, snap: &TraySnapshot) {
    let Some(tray) = app.tray_by_id(TRAY_ID) else {
        return;
    };
    let icon_bytes = if snap.unread_count > 0 {
        ALERT_ICON_BYTES
    } else {
        NORMAL_ICON_BYTES
    };
    if let Ok(icon) = Image::from_bytes(icon_bytes) {
        let _ = tray.set_icon(Some(icon));
    }
    let _ = tray.set_tooltip(Some(snap.tooltip_text()));
    if let Ok(menu) = build_tray_menu(app, snap) {
        let _ = tray.set_menu(Some(menu));
    }
}
