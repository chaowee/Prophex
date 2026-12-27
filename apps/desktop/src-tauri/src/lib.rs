mod alerts_watch;
mod boot_state;
mod desktop_copy;
mod desktop_copy_generated;
mod desktop_error;
mod gateway;
mod gateway_io;
#[cfg(target_os = "windows")]
mod gateway_job;
mod gateway_policy;
mod navigation;
mod notify;
mod paths;
mod pdf_export;
mod save_export;
mod shell;
mod sound;
mod tray;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use tauri::webview::NewWindowResponse;
use tauri::window::Color;
use tauri::{AppHandle, Emitter, Manager, State, WebviewUrl, WebviewWindowBuilder, WindowEvent};
use tokio::sync::Notify;

use crate::boot_state::{BootMachine, BootStage};
use crate::desktop_copy::{load_language_file, Language};
use crate::desktop_error::ErrorPayload;
use crate::gateway::{GatewayManager, WatchdogExhaustedCallback};
use crate::navigation::is_allowed_navigation;
use crate::notify::{bring_main_window_to_front, register_toast_identity, show_alert_toast};
use crate::paths::DesktopPaths;
use crate::shell::{open_folder_in_explorer, open_url_in_browser};
use crate::tray::{init_tray, refresh_tray, TraySnapshot};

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
    stage: &'static str,
    language: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    error: Option<ErrorPayload>,
}

struct AppState {
    paths: Mutex<DesktopPaths>,
    gateway: Arc<GatewayManager>,
    boot_state: Arc<Mutex<BootMachine>>,
    tray_state: Arc<Mutex<TraySnapshot>>,
    refresh_notify: Arc<Notify>,
    in_workspace: AtomicBool,
    first_hide_notified: AtomicBool,
    exiting: AtomicBool,
    booting: AtomicBool,
    watcher_started: AtomicBool,
}

impl AppState {
    fn current_paths(&self) -> DesktopPaths {
        self.paths
            .lock()
            .map(|g| g.clone())
            .expect("app paths mutex poisoned")
    }

    fn current_language(&self) -> Language {
        self.tray_state
            .lock()
            .map(|guard| guard.language())
            .unwrap_or_default()
    }
}

struct BootingGuard<'a>(&'a AtomicBool);

impl Drop for BootingGuard<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::SeqCst);
    }
}

fn boot_state_payload(
    stage: BootStage,
    language: Language,
    error: Option<ErrorPayload>,
) -> BootStatePayload {
    BootStatePayload {
        stage: stage.as_str(),
        language: language.code().to_string(),
        error,
    }
}

#[tauri::command]
fn desktop_get_boot_state(state: State<'_, Arc<AppState>>) -> BootStatePayload {
    let language = state.current_language();
    state
        .boot_state
        .lock()
        .map(|machine| boot_state_payload(machine.stage(), language, machine.error()))
        .unwrap_or_else(|_| {
            boot_state_payload(
                BootStage::Error,
                language,
                Some(ErrorPayload::new("error.boot_state_lock")),
            )
        })
}

#[tauri::command]
fn desktop_retry_boot(app: AppHandle, state: State<'_, Arc<AppState>>) {
    if state.exiting.load(Ordering::SeqCst) {
        return;
    }
    let current = state.current_paths();
    if current.python_exe.as_os_str().is_empty() {
        match DesktopPaths::resolve() {
            Ok(resolved) => {
                let resolved_language = load_language_file(&resolved.data_dir)
                    .unwrap_or_else(Language::from_system_locale);
                if let Ok(mut guard) = state.paths.lock() {
                    *guard = resolved.clone();
                }
                if let Ok(mut guard) = state.tray_state.lock() {
                    guard.language = resolved_language.code().to_string();
                    guard.mark_not_ready();
                }
                let toast_icon = resolved.ensure_toast_icon(ICON_PNG_BYTES);
                register_toast_identity(toast_icon.as_deref());
                state.gateway.update_paths(resolved);
            }
            Err(error) => {
                emit_boot_state(&app, state.inner(), BootStage::Error, Some(error));
                return;
            }
        }
    }
    launch_gateway_boot(app, Arc::clone(state.inner()));
}

#[tauri::command]
fn desktop_handoff_to_workspace(
    app: AppHandle,
    state: State<'_, Arc<AppState>>,
) -> Result<(), ErrorPayload> {
    let conn = state
        .gateway
        .connection()
        .ok_or_else(|| ErrorPayload::new("error.gateway_not_ready"))?;
    let can_handoff = state
        .boot_state
        .lock()
        .map(|machine| {
            machine.can_handoff(
                true,
                state.in_workspace.load(Ordering::SeqCst),
                state.exiting.load(Ordering::SeqCst),
            )
        })
        .unwrap_or(false);
    if !can_handoff {
        return Err(ErrorPayload::new("error.gateway_not_ready"));
    }
    let url =
        tauri::Url::parse(&format!("{}/?desktop_handoff=1", conn.base_url)).map_err(|error| {
            ErrorPayload::new("error.workspace_url_parse").with_text("error", error.to_string())
        })?;
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| ErrorPayload::new("error.main_window_missing"))?;
    window.navigate(url).map_err(|error| {
        ErrorPayload::new("error.workspace_navigate").with_text("error", error.to_string())
    })?;
    state.in_workspace.store(true, Ordering::SeqCst);
    Ok(())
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
    let data_dir = state.current_paths().data_dir;
    open_folder_in_explorer(&data_dir);
}

#[tauri::command]
fn desktop_sync_state(state: State<'_, Arc<AppState>>) {
    state.refresh_notify.notify_one();
}

#[tauri::command]
async fn desktop_export_pdf(
    app: AppHandle,
    state: State<'_, Arc<AppState>>,
    suggested_file_name: String,
) -> Result<pdf_export::PdfExportResult, ErrorPayload> {
    let paths = state.current_paths();
    let state_file = paths.last_export_dir_file();
    let initial_dir = save_export::resolve_export_initial_dir(&state_file, &paths.exports_dir());
    let language = state.current_language();
    let result =
        pdf_export::export_current_page_to_pdf(app, initial_dir, suggested_file_name, language)
            .await?;
    if result.saved {
        if let Some(saved_path) = result.path.as_deref() {
            save_export::remember_export_dir(&state_file, std::path::Path::new(saved_path));
        }
    }
    Ok(result)
}

#[tauri::command]
async fn desktop_save_text_export(
    app: AppHandle,
    state: State<'_, Arc<AppState>>,
    suggested_file_name: String,
    contents: String,
    format: save_export::TextExportFormat,
) -> Result<save_export::SaveExportResult, ErrorPayload> {
    let paths = state.current_paths();
    let state_file = paths.last_export_dir_file();
    let initial_dir = save_export::resolve_export_initial_dir(&state_file, &paths.exports_dir());
    let language = state.current_language();
    let result = save_export::save_text_export(
        app,
        initial_dir,
        suggested_file_name,
        contents,
        format,
        language,
    )
    .await?;
    if result.saved {
        if let Some(saved_path) = result.path.as_deref() {
            save_export::remember_export_dir(&state_file, std::path::Path::new(saved_path));
        }
    }
    Ok(result)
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
        let snapshot = state
            .tray_state
            .lock()
            .map(|guard| guard.clone())
            .unwrap_or_default();
        let (title, body) = snapshot.tray_background_notification();
        show_alert_toast(app, &title, &body, None, None, false);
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

fn emit_boot_state(
    app: &AppHandle,
    state: &Arc<AppState>,
    stage: BootStage,
    error: Option<ErrorPayload>,
) {
    let payload = boot_state_payload(stage, state.current_language(), error.clone());
    if let Ok(mut machine) = state.boot_state.lock() {
        machine.transition(stage, error);
    }
    let _ = app.emit("prophex://boot-state", payload.clone());

    // 启动过渡页可能晚于并行冷启动完成注册监听；对终态做短周期幂等补发，防止丢失交棒信号。
    if stage.is_terminal() {
        let retry_app = app.clone();
        let retry_state = Arc::clone(state);
        tauri::async_runtime::spawn(async move {
            for _ in 0..16 {
                tokio::time::sleep(std::time::Duration::from_millis(250)).await;
                let replay = match retry_state.boot_state.lock() {
                    Ok(machine) => machine
                        .should_replay(
                            stage,
                            retry_state.in_workspace.load(Ordering::SeqCst),
                            retry_state.exiting.load(Ordering::SeqCst),
                        )
                        .then(|| {
                            boot_state_payload(
                                machine.stage(),
                                retry_state.current_language(),
                                machine.error(),
                            )
                        }),
                    Err(_) => None,
                };
                let Some(payload) = replay else {
                    break;
                };
                let _ = retry_app.emit("prophex://boot-state", payload);
            }
        });
    }
}

fn launch_gateway_boot(app: AppHandle, state: Arc<AppState>) {
    if state.booting.swap(true, Ordering::SeqCst) {
        return;
    }
    emit_boot_state(&app, &state, BootStage::StartingGateway, None);
    std::thread::spawn(move || {
        let _boot_guard = BootingGuard(&state.booting);
        let stage_app = app.clone();
        let stage_state = Arc::clone(&state);
        let exhaust_app = app.clone();
        let exhaust_state = Arc::clone(&state);
        let on_watchdog_exhausted: WatchdogExhaustedCallback =
            Arc::new(move |reason: ErrorPayload| {
                emit_boot_state(
                    &exhaust_app,
                    &exhaust_state,
                    BootStage::Error,
                    Some(reason.clone()),
                );
                let snapshot = exhaust_state
                    .tray_state
                    .lock()
                    .map(|mut guard| {
                        guard.mark_not_ready();
                        guard.clone()
                    })
                    .unwrap_or_default();
                refresh_tray(&exhaust_app, &snapshot);
                let (title, body) = snapshot.watchdog_notification(&reason);
                show_alert_toast(&exhaust_app, &title, &body, None, None, true);
            });
        match state.gateway.start_and_wait(
            move |stage| {
                emit_boot_state(&stage_app, &stage_state, stage, None);
            },
            Some(on_watchdog_exhausted),
        ) {
            Ok(_conn) => {
                if !state.watcher_started.swap(true, Ordering::SeqCst) {
                    let data_dir = state.current_paths().data_dir;
                    alerts_watch::spawn_alert_watcher(
                        app.clone(),
                        Arc::clone(&state.gateway),
                        Arc::clone(&state.tray_state),
                        Arc::clone(&state.refresh_notify),
                        data_dir,
                    );
                }
                state.refresh_notify.notify_one();
                emit_boot_state(&app, &state, BootStage::Ready, None);
            }
            Err(error) => {
                emit_boot_state(&app, &state, BootStage::Error, Some(error));
            }
        }
    });
}

pub fn run() {
    let resolved_paths = DesktopPaths::resolve();

    let mut builder = tauri::Builder::default();

    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            let exiting = app
                .try_state::<Arc<AppState>>()
                .map(|state| state.exiting.load(Ordering::SeqCst))
                .unwrap_or(false);
            if !exiting {
                bring_main_window_to_front(app);
            }
        }));
    }

    builder
        .setup(move |app| {
            let (paths, bootstrap_webview_dir, initial_error) = match resolved_paths {
                Ok(p) => {
                    let (webview_dir, write_error) = p.prepare_bootstrap_webview_dir();
                    (p, webview_dir, write_error)
                }
                Err(msg) => {
                    let fallback_root = std::env::temp_dir().join("prophex-fallback");
                    let fallback = DesktopPaths {
                        app_root: std::env::current_dir().unwrap_or_default(),
                        python_exe: std::path::PathBuf::new(),
                        web_dist: std::path::PathBuf::new(),
                        gateway_src: None,
                        data_dir: fallback_root.clone(),
                        webview_dir: fallback_root.join("webview"),
                        toast_icon_file: fallback_root.join("prophex-icon.png"),
                    };
                    let webview_dir = fallback.webview_dir.clone();
                    let _ = std::fs::create_dir_all(&webview_dir);
                    (fallback, webview_dir, Some(msg))
                }
            };

            let initial_language =
                load_language_file(&paths.data_dir).unwrap_or_else(Language::from_system_locale);
            let toast_icon = if initial_error.is_none() {
                paths.ensure_toast_icon(ICON_PNG_BYTES)
            } else {
                None
            };
            register_toast_identity(toast_icon.as_deref());

            let state = Arc::new(AppState {
                gateway: Arc::new(GatewayManager::new(paths.clone())),
                paths: Mutex::new(paths),
                boot_state: Arc::new(Mutex::new(BootMachine::new(initial_error.clone()))),
                tray_state: Arc::new(Mutex::new(TraySnapshot {
                    language: initial_language.code().to_string(),
                    ..TraySnapshot::default()
                })),
                refresh_notify: Arc::new(Notify::new()),
                in_workspace: AtomicBool::new(false),
                first_hide_notified: AtomicBool::new(false),
                exiting: AtomicBool::new(false),
                booting: AtomicBool::new(false),
                watcher_started: AtomicBool::new(false),
            });

            app.manage(Arc::clone(&state));

            // 尽早在独立线程拉起本地网关，与 WebView2 窗口初始化和托盘创建并行推进冷启动。
            if initial_error.is_none() {
                launch_gateway_boot(app.handle().clone(), Arc::clone(&state));
            }

            let nav_gateway = Arc::clone(&state.gateway);
            let main_window =
                match WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                    .title(crate::desktop_copy::text(initial_language, "app.name"))
                    .inner_size(1420.0, 880.0)
                    .min_inner_size(1160.0, 620.0)
                    .center()
                    .decorations(false)
                    .shadow(true)
                    .background_color(Color(250, 250, 250, 255))
                    .data_directory(bootstrap_webview_dir)
                    .initialization_script(DESKTOP_INIT_SCRIPT)
                    .on_navigation(move |url| is_allowed_navigation(url, &nav_gateway))
                    .on_new_window(|url, _features| {
                        if matches!(url.scheme(), "http" | "https" | "mailto") {
                            open_url_in_browser(url.as_str());
                        }
                        NewWindowResponse::Deny
                    })
                    .build()
                {
                    Ok(win) => win,
                    Err(err) => {
                        state.gateway.shutdown_gracefully();
                        return Err(err.into());
                    }
                };

            #[cfg(target_os = "windows")]
            crate::shell::apply_windows_rounded_corners(&main_window);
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

            let open_state = Arc::clone(&state);
            let on_open_data = Arc::new(move || {
                let data_dir = open_state.current_paths().data_dir;
                open_folder_in_explorer(&data_dir);
            });

            let quit_app = app.handle().clone();
            let quit_state = Arc::clone(&state);
            let on_quit = Arc::new(move || {
                trigger_graceful_exit(quit_app.clone(), Arc::clone(&quit_state));
            });

            if let Err(err) = init_tray(
                app.handle(),
                Arc::clone(&state.tray_state),
                on_toggle_mute,
                on_ack_all,
                on_open_data,
                on_quit,
            ) {
                state.gateway.shutdown_gracefully();
                return Err(err.into());
            }

            // 托盘创建期间若并行网关同步已更新状态，此处补刷一次，防止托盘停留在启动中。
            if let Ok(latest) = state.tray_state.lock().map(|g| g.clone()) {
                refresh_tray(app.handle(), &latest);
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
            desktop_save_text_export,
            desktop_quit,
        ])
        .build(tauri::generate_context!())
        .expect("error while building Prophex desktop shell")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app_handle.try_state::<Arc<AppState>>() {
                    state.exiting.store(true, Ordering::SeqCst);
                    state.gateway.shutdown_gracefully();
                }
            }
        });
}
