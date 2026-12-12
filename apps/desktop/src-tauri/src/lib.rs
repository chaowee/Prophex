mod alerts_watch;
mod gateway;
mod notify;
mod paths;
mod pdf_export;
mod sound;
mod tray;

use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use tauri::webview::NewWindowResponse;
use tauri::window::Color;
use tauri::{AppHandle, Emitter, Manager, State, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tokio::sync::Notify;

use crate::gateway::{GatewayManager, WatchdogExhaustedCallback};
use crate::notify::{bring_main_window_to_front, register_toast_identity, show_alert_toast};
use crate::paths::DesktopPaths;
use crate::tray::{init_tray, TraySnapshot};

const ICON_PNG_BYTES: &[u8] = include_bytes!("../icons/icon.png");

/// 在每次文档解析之前注入桌面宿主标识；若刚从启动动画交棒，则首帧挂上纯纸白交棒幕布类防止闪烁。
const DESKTOP_INIT_SCRIPT: &str = r#"
(() => {
  window.__PROPHEX_DESKTOP__ = true;
  if (window.location && window.location.search && window.location.search.indexOf("desktop_handoff=1") !== -1) {
    document.documentElement.classList.add("is-desktop-handoff");
  }
})();
"#;

#[derive(Clone, Serialize)]
struct BootStatePayload {
    stage: String,
    detail: Option<String>,
}

struct AppState {
    paths: DesktopPaths,
    gateway: Arc<GatewayManager>,
    boot_state: Arc<Mutex<BootStatePayload>>,
    tray_state: Arc<Mutex<TraySnapshot>>,
    refresh_notify: Arc<Notify>,
    in_workspace: AtomicBool,
    first_hide_notified: AtomicBool,
    exiting: AtomicBool,
    booting: AtomicBool,
    watcher_started: AtomicBool,
}

struct BootingGuard<'a>(&'a AtomicBool);

impl Drop for BootingGuard<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

#[tauri::command]
fn desktop_get_boot_state(state: State<'_, Arc<AppState>>) -> BootStatePayload {
    state
        .boot_state
        .lock()
        .map(|g| g.clone())
        .unwrap_or(BootStatePayload {
            stage: "starting_gateway".to_string(),
            detail: None,
        })
}

#[tauri::command]
fn desktop_retry_boot(app: AppHandle, state: State<'_, Arc<AppState>>) {
    launch_gateway_boot(app, Arc::clone(state.inner()));
}

#[tauri::command]
fn desktop_handoff_to_workspace(
    app: AppHandle,
    state: State<'_, Arc<AppState>>,
) -> Result<(), String> {
    let conn = state
        .gateway
        .connection()
        .ok_or_else(|| "本地网关尚未就绪。".to_string())?;
    let url = tauri::Url::parse(&format!("{}/?desktop_handoff=1", conn.base_url))
        .map_err(|e| format!("无法解析工作台地址：{e}"))?;
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "主窗口不存在。".to_string())?;
    state.in_workspace.store(true, Ordering::SeqCst);
    window
        .navigate(url)
        .map_err(|e| format!("跳转工作台失败：{e}"))
}

#[tauri::command]
fn desktop_window_minimize(app: AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.minimize();
    }
}

#[tauri::command]
fn desktop_window_toggle_maximize(app: AppHandle) -> bool {
    if let Some(window) = app.get_webview_window("main") {
        let is_max = window.is_maximized().unwrap_or(false);
        if is_max {
            let _ = window.unmaximize();
            return false;
        }
        let _ = window.maximize();
        return true;
    }
    false
}

#[tauri::command]
fn desktop_window_is_maximized(app: AppHandle) -> bool {
    app.get_webview_window("main")
        .and_then(|w| w.is_maximized().ok())
        .unwrap_or(false)
}

#[tauri::command]
fn desktop_window_hide_to_tray(app: AppHandle, state: State<'_, Arc<AppState>>) {
    hide_to_tray(&app, state.inner());
}

#[tauri::command]
fn desktop_open_data_dir(state: State<'_, Arc<AppState>>) {
    open_folder_in_explorer(&state.paths.data_dir);
}

#[tauri::command]
fn desktop_sync_state(state: State<'_, Arc<AppState>>) {
    state.refresh_notify.notify_one();
}

#[tauri::command]
async fn desktop_export_pdf(
    app: AppHandle,
    suggested_file_name: String,
) -> Result<pdf_export::PdfExportResult, String> {
    pdf_export::export_current_page_to_pdf(app, suggested_file_name).await
}

#[tauri::command]
fn desktop_quit(app: AppHandle, state: State<'_, Arc<AppState>>) {
    trigger_graceful_exit(app, Arc::clone(state.inner()));
}

fn hide_to_tray(app: &AppHandle, state: &Arc<AppState>) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide();
    }
    if !state.first_hide_notified.swap(true, Ordering::SeqCst) {
        let en = state
            .tray_state
            .lock()
            .map(|g| g.is_english())
            .unwrap_or(false);
        let title = if en {
            "Prophex is running in the tray"
        } else {
            "Prophex 已在系统托盘后台运行"
        };
        let body = if en {
            "Armed price alerts stay active. Right-click the tray icon to quit."
        } else {
            "设防触价提醒持续监控中；右键点击托盘图标可彻底退出。"
        };
        show_alert_toast(app, title, body, None, None, false);
    }
}

fn trigger_graceful_exit(app: AppHandle, state: Arc<AppState>) {
    if state.exiting.swap(true, Ordering::SeqCst) {
        return;
    }
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide();
    }
    std::thread::spawn(move || {
        state.gateway.shutdown_gracefully();
        app.exit(0);
    });
}

fn emit_boot_state(app: &AppHandle, state: &Arc<AppState>, stage: &str, detail: Option<String>) {
    let payload = BootStatePayload {
        stage: stage.to_string(),
        detail,
    };
    if let Ok(mut guard) = state.boot_state.lock() {
        *guard = payload.clone();
    }
    let _ = app.emit("prophex://boot-state", payload);
}

fn launch_gateway_boot(app: AppHandle, state: Arc<AppState>) {
    if state.booting.swap(true, Ordering::SeqCst) {
        return;
    }
    emit_boot_state(&app, &state, "starting_gateway", None);
    std::thread::spawn(move || {
        let _boot_guard = BootingGuard(&state.booting);
        let stage_app = app.clone();
        let stage_state = Arc::clone(&state);
        let exhaust_app = app.clone();
        let exhaust_state = Arc::clone(&state);
        let on_watchdog_exhausted: WatchdogExhaustedCallback = Arc::new(move |reason: String| {
            emit_boot_state(&exhaust_app, &exhaust_state, "error", Some(reason.clone()));
            let en = exhaust_state
                .tray_state
                .lock()
                .map(|g| g.is_english())
                .unwrap_or(false);
            let title = if en {
                "Prophex · Local gateway stopped"
            } else {
                "Prophex · 本地网关多次崩溃已停止重启"
            };
            let body = if en {
                format!("Restart limit reached: {reason}")
            } else {
                format!("已达到最大自动重启次数：{reason}")
            };
            show_alert_toast(&exhaust_app, title, &body, None, None, true);
        });
        match state.gateway.start_and_wait(
            move |stage| {
                emit_boot_state(&stage_app, &stage_state, stage, None);
            },
            Some(on_watchdog_exhausted),
        ) {
            Ok(_conn) => {
                if !state.watcher_started.swap(true, Ordering::SeqCst) {
                    alerts_watch::spawn_alert_watcher(
                        app.clone(),
                        Arc::clone(&state.gateway),
                        Arc::clone(&state.tray_state),
                        Arc::clone(&state.refresh_notify),
                    );
                }
                emit_boot_state(&app, &state, "ready", None);
            }
            Err(message) => {
                emit_boot_state(&app, &state, "error", Some(message));
            }
        }
    });
}

#[cfg(target_os = "windows")]
fn apply_windows_rounded_corners(window: &tauri::WebviewWindow) {
    use windows_sys::Win32::Graphics::Dwm::{
        DwmSetWindowAttribute, DWMWCP_ROUND, DWMWA_WINDOW_CORNER_PREFERENCE,
    };
    if let Ok(raw_hwnd) = window.hwnd() {
        let preference = DWMWCP_ROUND;
        unsafe {
            let _ = DwmSetWindowAttribute(
                raw_hwnd.0,
                DWMWA_WINDOW_CORNER_PREFERENCE as u32,
                &preference as *const _ as *const std::ffi::c_void,
                std::mem::size_of_val(&preference) as u32,
            );
        }
    }
}

#[cfg(target_os = "windows")]
fn shell_open(target: &str) {
    use windows_sys::Win32::UI::Shell::ShellExecuteW;
    use windows_sys::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

    let op: Vec<u16> = "open".encode_utf16().chain(std::iter::once(0)).collect();
    let file: Vec<u16> = target.encode_utf16().chain(std::iter::once(0)).collect();
    unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            op.as_ptr(),
            file.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            SW_SHOWNORMAL,
        );
    }
}

fn open_url_in_browser(url: &str) {
    #[cfg(target_os = "windows")]
    shell_open(url);
    #[cfg(not(target_os = "windows"))]
    let _ = url;
}

fn open_folder_in_explorer(dir: &Path) {
    let _ = std::fs::create_dir_all(dir);
    #[cfg(target_os = "windows")]
    shell_open(&dir.to_string_lossy());
    #[cfg(not(target_os = "windows"))]
    let _ = dir;
}

pub fn run() {
    let resolved_paths = DesktopPaths::resolve();

    let mut builder = tauri::Builder::default();

    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            bring_main_window_to_front(app);
        }));
    }

    builder
        .setup(move |app| {
            let (paths, initial_error) = match resolved_paths {
                Ok(p) => (p, None),
                Err(msg) => {
                    let fallback = DesktopPaths {
                        app_root: std::env::current_dir().unwrap_or_default(),
                        python_exe: std::path::PathBuf::new(),
                        web_dist: std::path::PathBuf::new(),
                        gateway_src: None,
                        data_dir: std::env::temp_dir().join("prophex-fallback"),
                        webview_dir: std::env::temp_dir().join("prophex-fallback").join("webview"),
                        toast_icon_file: std::env::temp_dir()
                            .join("prophex-fallback")
                            .join("prophex-icon.png"),
                    };
                    (fallback, Some(msg))
                }
            };

            let toast_icon = paths.ensure_toast_icon(ICON_PNG_BYTES);
            register_toast_identity(toast_icon.as_deref());

            let state = Arc::new(AppState {
                gateway: Arc::new(GatewayManager::new(paths.clone())),
                paths: paths.clone(),
                boot_state: Arc::new(Mutex::new(BootStatePayload {
                    stage: if initial_error.is_some() {
                        "error".to_string()
                    } else {
                        "starting_gateway".to_string()
                    },
                    detail: initial_error.clone(),
                })),
                tray_state: Arc::new(Mutex::new(TraySnapshot::default())),
                refresh_notify: Arc::new(Notify::new()),
                in_workspace: AtomicBool::new(false),
                first_hide_notified: AtomicBool::new(false),
                exiting: AtomicBool::new(false),
                booting: AtomicBool::new(false),
                watcher_started: AtomicBool::new(false),
            });

            app.manage(Arc::clone(&state));

            let _ = std::fs::create_dir_all(&paths.webview_dir);
            let main_window = WebviewWindowBuilder::new(
                app,
                "main",
                WebviewUrl::App("index.html".into()),
            )
            .title("Prophex")
            .inner_size(1420.0, 880.0)
            .min_inner_size(1200.0, 700.0)
            .center()
            .decorations(false)
            .shadow(true)
            .background_color(Color(250, 250, 250, 255))
            .data_directory(paths.webview_dir.clone())
            .initialization_script(DESKTOP_INIT_SCRIPT)
            .on_new_window(|url, _features| {
                if matches!(url.scheme(), "http" | "https") {
                    open_url_in_browser(url.as_str());
                }
                NewWindowResponse::Deny
            })
            .build()?;

            #[cfg(target_os = "windows")]
            apply_windows_rounded_corners(&main_window);
            #[cfg(not(target_os = "windows"))]
            let _ = main_window;

            let mute_app = app.handle().clone();
            let mute_state = Arc::clone(&state);
            let on_toggle_mute = Arc::new(move || {
                if let Some(conn) = mute_state.gateway.connection() {
                    alerts_watch::toggle_sound_muted(
                        mute_app.clone(),
                        conn,
                        Arc::clone(&mute_state.tray_state),
                        Arc::clone(&mute_state.refresh_notify),
                    );
                }
            });

            let ack_app = app.handle().clone();
            let ack_state = Arc::clone(&state);
            let on_ack_all = Arc::new(move || {
                if let Some(conn) = ack_state.gateway.connection() {
                    alerts_watch::acknowledge_all_alerts(
                        ack_app.clone(),
                        conn,
                        Arc::clone(&ack_state.refresh_notify),
                    );
                }
            });

            let data_dir = paths.data_dir.clone();
            let on_open_data = Arc::new(move || {
                open_folder_in_explorer(&data_dir);
            });

            let quit_app = app.handle().clone();
            let quit_state = Arc::clone(&state);
            let on_quit = Arc::new(move || {
                trigger_graceful_exit(quit_app.clone(), Arc::clone(&quit_state));
            });

            init_tray(
                app.handle(),
                Arc::clone(&state.tray_state),
                on_toggle_mute,
                on_ack_all,
                on_open_data,
                on_quit,
            )?;

            if initial_error.is_none() {
                launch_gateway_boot(app.handle().clone(), Arc::clone(&state));
            }

            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() != "main" {
                return;
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                let state = window.state::<Arc<AppState>>();
                if state.exiting.load(Ordering::SeqCst) {
                    return;
                }
                api.prevent_close();
                if state.in_workspace.load(Ordering::SeqCst) {
                    hide_to_tray(window.app_handle(), state.inner());
                } else {
                    trigger_graceful_exit(window.app_handle().clone(), Arc::clone(state.inner()));
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            desktop_get_boot_state,
            desktop_retry_boot,
            desktop_handoff_to_workspace,
            desktop_window_minimize,
            desktop_window_toggle_maximize,
            desktop_window_is_maximized,
            desktop_window_hide_to_tray,
            desktop_open_data_dir,
            desktop_sync_state,
            desktop_export_pdf,
            desktop_quit,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Prophex desktop shell");
}
