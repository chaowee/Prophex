use std::path::Path;
use std::sync::OnceLock;

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager};

#[cfg(target_os = "windows")]
use crate::desktop_copy::{self, Language};

const APP_USER_MODEL_ID: &str = "Prophex.Desktop";
static ACTIVE_AUMID: OnceLock<String> = OnceLock::new();

#[derive(Clone, Serialize)]
pub struct FocusAlertPayload {
    pub symbol: Option<String>,
    pub alert_id: Option<String>,
    pub open_popover: bool,
}

#[cfg(target_os = "windows")]
fn to_wide_null(value: &str) -> Vec<u16> {
    value.encode_utf16().chain(std::iter::once(0)).collect()
}

/// 便携版无开始菜单快捷方式时，在当前用户 HKCU 注册 AUMID（无需管理员权限）并绑定当前进程，
/// 让原生 Windows Toast 显示 "Prophex" 名称与图标，同时支持点击通知回调唤窗定位。
/// 注册失败时平滑回退到系统内置 PowerShell AUMID，确保通知仍能送达。
pub fn register_toast_identity(icon_path: Option<&Path>) {
    let resolved = resolve_and_register_aumid(icon_path);
    let _ = ACTIVE_AUMID.set(resolved);
}

#[cfg(target_os = "windows")]
fn resolve_and_register_aumid(icon_path: Option<&Path>) -> String {
    use windows_sys::Win32::Foundation::ERROR_SUCCESS;
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegCreateKeyExW, RegSetValueExW, HKEY, HKEY_CURRENT_USER, KEY_WRITE, REG_SZ,
    };
    use windows_sys::Win32::UI::Shell::SetCurrentProcessExplicitAppUserModelID;

    let app_id_wide = to_wide_null(APP_USER_MODEL_ID);
    unsafe {
        let _ = SetCurrentProcessExplicitAppUserModelID(app_id_wide.as_ptr());
    }

    let subkey = to_wide_null(&format!(
        "Software\\Classes\\AppUserModelId\\{APP_USER_MODEL_ID}"
    ));
    let mut hkey: HKEY = std::ptr::null_mut();
    let status = unsafe {
        RegCreateKeyExW(
            HKEY_CURRENT_USER,
            subkey.as_ptr(),
            0,
            std::ptr::null_mut(),
            0,
            KEY_WRITE,
            std::ptr::null(),
            &mut hkey,
            std::ptr::null_mut(),
        )
    };
    if status != ERROR_SUCCESS || hkey.is_null() {
        return tauri_winrt_notification::Toast::POWERSHELL_APP_ID.to_string();
    }

    let write_sz = |name: &str, val: &str| {
        let name_w = to_wide_null(name);
        let val_w = to_wide_null(val);
        let byte_len = (val_w.len() * std::mem::size_of::<u16>()) as u32;
        unsafe {
            RegSetValueExW(
                hkey,
                name_w.as_ptr(),
                0,
                REG_SZ,
                val_w.as_ptr() as *const u8,
                byte_len,
            )
        }
    };

    let name_ok = write_sz(
        "DisplayName",
        desktop_copy::text(Language::ZhCn, "app.name"),
    ) == ERROR_SUCCESS;
    if let Some(icon) = icon_path {
        let _ = write_sz("IconUri", &icon.to_string_lossy());
    }
    unsafe {
        RegCloseKey(hkey);
    }

    if name_ok {
        APP_USER_MODEL_ID.to_string()
    } else {
        tauri_winrt_notification::Toast::POWERSHELL_APP_ID.to_string()
    }
}

#[cfg(not(target_os = "windows"))]
fn resolve_and_register_aumid(_icon_path: Option<&Path>) -> String {
    APP_USER_MODEL_ID.to_string()
}

pub fn bring_main_window_to_front(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        if window.is_minimized().unwrap_or(false) {
            let _ = window.unminimize();
        }
        let _ = window.show();
        let _ = window.set_focus();
    }
}

pub fn show_alert_toast(
    app: &AppHandle,
    title: &str,
    body: &str,
    symbol: Option<String>,
    alert_id: Option<String>,
    open_popover: bool,
) {
    #[cfg(target_os = "windows")]
    {
        let aumid = ACTIVE_AUMID
            .get()
            .cloned()
            .unwrap_or_else(|| tauri_winrt_notification::Toast::POWERSHELL_APP_ID.to_string());
        let title_owned = title.to_string();
        let body_owned = body.to_string();
        let app_handle = app.clone();
        std::thread::spawn(move || {
            let click_app = app_handle.clone();
            let click_symbol = symbol.clone();
            let click_alert_id = alert_id.clone();
            let toast = tauri_winrt_notification::Toast::new(&aumid)
                .title(&title_owned)
                .text1(&body_owned)
                .sound(None)
                .on_activated(move |_action| {
                    bring_main_window_to_front(&click_app);
                    if click_symbol.is_some() || open_popover {
                        let _ = click_app.emit(
                            "prophex://focus-alert",
                            FocusAlertPayload {
                                symbol: click_symbol.clone(),
                                alert_id: click_alert_id.clone(),
                                open_popover,
                            },
                        );
                    }
                    Ok(())
                });
            if toast.show().is_err() && aumid != tauri_winrt_notification::Toast::POWERSHELL_APP_ID
            {
                let fallback_app = app_handle.clone();
                let _ = tauri_winrt_notification::Toast::new(
                    tauri_winrt_notification::Toast::POWERSHELL_APP_ID,
                )
                .title(&title_owned)
                .text1(&body_owned)
                .sound(None)
                .on_activated(move |_action| {
                    bring_main_window_to_front(&fallback_app);
                    if symbol.is_some() || open_popover {
                        let _ = fallback_app.emit(
                            "prophex://focus-alert",
                            FocusAlertPayload {
                                symbol: symbol.clone(),
                                alert_id: alert_id.clone(),
                                open_popover,
                            },
                        );
                    }
                    Ok(())
                })
                .show();
            }
        });
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = (app, title, body, symbol, alert_id, open_popover);
    }
}
