use std::sync::{Arc, Mutex};

use serde::Deserialize;
use tauri::image::Image;
use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Wry};

use crate::desktop_copy::{self, format_template, Language};
use crate::desktop_error::ErrorPayload;
use crate::notify::{bring_main_window_to_front, FocusAlertPayload};

pub const TRAY_ID: &str = "main-tray";

const NORMAL_ICON_BYTES: &[u8] = include_bytes!("../icons/tray-normal.png");
const ALERT_ICON_BYTES: &[u8] = include_bytes!("../icons/tray-alert.png");

static LAST_RENDERED_TRAY: Mutex<Option<TraySnapshot>> = Mutex::new(None);

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct TraySummaryMenuCopy {
    pub open: String,
    pub sound_on: String,
    pub sound_off: String,
    pub open_data: String,
    pub quit: String,
    pub latest: String,
    pub ack_all: String,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct TraySummaryNotificationCopy {
    pub alert_title: String,
    pub alert_offline_title: String,
    pub alert_body: String,
    pub offline_title: String,
    pub offline_body: String,
    pub tray_title: String,
    pub tray_body: String,
    pub watchdog_title: String,
    pub watchdog_body: String,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq)]
pub struct TraySummaryCopy {
    pub tooltip_starting: String,
    pub tooltip_idle: String,
    pub tooltip_unread: String,
    pub tooltip_armed: String,
    pub status_starting: String,
    pub status_unread: String,
    pub status_no_armed: String,
    pub status_monitoring: String,
    pub status_waiting: String,
    pub menu: TraySummaryMenuCopy,
    pub notifications: TraySummaryNotificationCopy,
}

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
    pub copy: Option<TraySummaryCopy>,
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
            copy: None,
        }
    }
}

impl TraySnapshot {
    pub fn language(&self) -> Language {
        Language::from_code(&self.language)
    }

    pub fn mark_not_ready(&mut self) {
        self.ready = false;
        self.stream_connected = false;
        self.armed_count = 0;
        self.unread_count = 0;
        self.latest_unread = None;
        self.copy = None;
    }

    fn localized<'a>(
        &'a self,
        key: &'static str,
        from_copy: impl FnOnce(&'a TraySummaryCopy) -> &'a str,
    ) -> &'a str {
        if self.ready {
            if let Some(copy) = self.copy.as_ref() {
                return from_copy(copy);
            }
        }
        desktop_copy::text(self.language(), key)
    }

    pub fn tooltip_text(&self) -> String {
        if !self.ready {
            return desktop_copy::text(self.language(), "tray.tooltip.starting").to_string();
        }
        if self.unread_count > 0 {
            let template =
                self.localized("tray.tooltip.unread", |copy| copy.tooltip_unread.as_str());
            return format_template(
                template,
                &[
                    ("unread", self.unread_count.to_string()),
                    ("armed", self.armed_count.to_string()),
                ],
            );
        }
        if self.armed_count > 0 {
            let template = self.localized("tray.tooltip.armed", |copy| copy.tooltip_armed.as_str());
            return format_template(template, &[("armed", self.armed_count.to_string())]);
        }
        self.localized("tray.tooltip.idle", |copy| copy.tooltip_idle.as_str())
            .to_string()
    }

    pub fn status_line(&self) -> String {
        if !self.ready {
            return desktop_copy::text(self.language(), "tray.status.starting").to_string();
        }
        if self.unread_count > 0 {
            let template = self.localized("tray.status.unread", |copy| copy.status_unread.as_str());
            return format_template(
                template,
                &[
                    ("unread", self.unread_count.to_string()),
                    ("armed", self.armed_count.to_string()),
                ],
            );
        }
        if self.armed_count == 0 {
            return self
                .localized("tray.status.no_armed", |copy| copy.status_no_armed.as_str())
                .to_string();
        }
        if self.stream_connected {
            let template = self.localized("tray.status.monitoring", |copy| {
                copy.status_monitoring.as_str()
            });
            format_template(template, &[("armed", self.armed_count.to_string())])
        } else {
            let template =
                self.localized("tray.status.waiting", |copy| copy.status_waiting.as_str());
            format_template(template, &[("armed", self.armed_count.to_string())])
        }
    }

    pub fn open_label(&self) -> String {
        self.localized("tray.menu.open", |copy| copy.menu.open.as_str())
            .to_string()
    }

    pub fn sound_label(&self) -> String {
        if self.sound_muted {
            self.localized("tray.menu.sound_off", |copy| copy.menu.sound_off.as_str())
                .to_string()
        } else {
            self.localized("tray.menu.sound_on", |copy| copy.menu.sound_on.as_str())
                .to_string()
        }
    }

    pub fn open_data_label(&self) -> String {
        self.localized("tray.menu.open_data", |copy| copy.menu.open_data.as_str())
            .to_string()
    }

    pub fn quit_label(&self) -> String {
        self.localized("tray.menu.quit", |copy| copy.menu.quit.as_str())
            .to_string()
    }

    pub fn ack_all_label(&self) -> String {
        self.localized("tray.menu.ack_all", |copy| copy.menu.ack_all.as_str())
            .to_string()
    }

    pub fn latest_label(&self, latest: &UnreadAlertBrief) -> String {
        let template = self.localized("tray.menu.latest", |copy| copy.menu.latest.as_str());
        format_template(
            template,
            &[
                ("symbol", latest.symbol.clone()),
                ("price", latest.price.clone()),
            ],
        )
    }

    pub fn tray_background_notification(&self) -> (String, String) {
        let title = self
            .localized("notification.tray.title", |copy| {
                copy.notifications.tray_title.as_str()
            })
            .to_string();
        let body = self
            .localized("notification.tray.body", |copy| {
                copy.notifications.tray_body.as_str()
            })
            .to_string();
        (title, body)
    }

    pub fn alert_notification(
        &self,
        symbol: &str,
        label: &str,
        price: &str,
        offline: bool,
    ) -> (String, String) {
        let title_template = if offline {
            self.localized("notification.alert_offline.title", |copy| {
                copy.notifications.alert_offline_title.as_str()
            })
        } else {
            self.localized("notification.alert.title", |copy| {
                copy.notifications.alert_title.as_str()
            })
        };
        let title = format_template(title_template, &[("symbol", symbol.to_string())]);
        let body_template = self.localized("notification.alert.body", |copy| {
            copy.notifications.alert_body.as_str()
        });
        let body = format_template(
            body_template,
            &[("label", label.to_string()), ("price", price.to_string())],
        );
        (title, body)
    }

    pub fn offline_summary_notification(&self, count: usize) -> (String, String) {
        let title = self
            .localized("notification.offline.title", |copy| {
                copy.notifications.offline_title.as_str()
            })
            .to_string();
        let body_template = self.localized("notification.offline.body", |copy| {
            copy.notifications.offline_body.as_str()
        });
        let body = format_template(body_template, &[("count", count.to_string())]);
        (title, body)
    }

    pub fn watchdog_notification(&self, reason: &ErrorPayload) -> (String, String) {
        let title = self
            .localized("notification.watchdog.title", |copy| {
                copy.notifications.watchdog_title.as_str()
            })
            .to_string();
        let body_template = self.localized("notification.watchdog.body", |copy| {
            copy.notifications.watchdog_body.as_str()
        });
        let reason_text = desktop_copy::render_error(self.language(), reason);
        let body = format_template(body_template, &[("reason", reason_text)]);
        (title, body)
    }
}

pub fn build_tray_menu(app: &AppHandle, snap: &TraySnapshot) -> tauri::Result<Menu<Wry>> {
    let open_item = MenuItemBuilder::with_id("open", snap.open_label()).build(app)?;
    let status_item = MenuItemBuilder::with_id("status", snap.status_line())
        .enabled(false)
        .build(app)?;
    let mute_item = MenuItemBuilder::with_id("toggle_mute", snap.sound_label())
        .enabled(snap.ready)
        .build(app)?;
    let data_item = MenuItemBuilder::with_id("open_data", snap.open_data_label()).build(app)?;
    let quit_item = MenuItemBuilder::with_id("quit", snap.quit_label()).build(app)?;

    let mut builder = MenuBuilder::new(app)
        .items(&[&open_item])
        .separator()
        .items(&[&status_item]);

    if let Some(latest) = &snap.latest_unread {
        let latest_item =
            MenuItemBuilder::with_id("open_latest", snap.latest_label(latest)).build(app)?;
        let ack_item = MenuItemBuilder::with_id("ack_all", snap.ack_all_label()).build(app)?;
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
    let initial = tray_state.lock().map(|g| g.clone()).unwrap_or_default();
    let menu = build_tray_menu(app, &initial)?;
    let icon = Image::from_bytes(if initial.unread_count > 0 {
        ALERT_ICON_BYTES
    } else {
        NORMAL_ICON_BYTES
    })?;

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

    if let Ok(mut guard) = LAST_RENDERED_TRAY.lock() {
        *guard = Some(initial);
    }

    Ok(())
}

pub fn refresh_tray(app: &AppHandle, snap: &TraySnapshot) {
    let Some(tray) = app.tray_by_id(TRAY_ID) else {
        return;
    };
    let Ok(mut guard) = LAST_RENDERED_TRAY.lock() else {
        return;
    };
    if guard.as_ref() == Some(snap) {
        return;
    }
    let prev_has_unread = guard.as_ref().map(|prev| prev.unread_count > 0);
    let prev_tooltip = guard.as_ref().map(TraySnapshot::tooltip_text);

    let mut rendered = true;
    let has_unread = snap.unread_count > 0;
    if prev_has_unread != Some(has_unread) {
        let icon_bytes = if has_unread {
            ALERT_ICON_BYTES
        } else {
            NORMAL_ICON_BYTES
        };
        match Image::from_bytes(icon_bytes) {
            Ok(icon) => {
                if tray.set_icon(Some(icon)).is_err() {
                    rendered = false;
                }
            }
            Err(_) => rendered = false,
        }
    }
    let next_tooltip = snap.tooltip_text();
    if prev_tooltip.as_deref() != Some(next_tooltip.as_str())
        && tray.set_tooltip(Some(next_tooltip)).is_err()
    {
        rendered = false;
    }
    match build_tray_menu(app, snap) {
        Ok(menu) => {
            if tray.set_menu(Some(menu)).is_err() {
                rendered = false;
            }
        }
        Err(_) => rendered = false,
    }
    if rendered {
        *guard = Some(snap.clone());
    }
}

#[cfg(test)]
#[path = "tray_tests.rs"]
mod tests;
