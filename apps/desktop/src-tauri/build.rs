const APP_COMMANDS: &[&str] = &[
    "desktop_get_boot_state",
    "desktop_retry_boot",
    "desktop_handoff_to_workspace",
    "desktop_window_minimize",
    "desktop_window_toggle_maximize",
    "desktop_window_is_maximized",
    "desktop_window_hide_to_tray",
    "desktop_open_data_dir",
    "desktop_sync_state",
    "desktop_export_pdf",
    "desktop_save_text_export",
    "desktop_quit",
];

fn main() {
    let attributes = tauri_build::Attributes::new()
        .app_manifest(tauri_build::AppManifest::new().commands(APP_COMMANDS));
    tauri_build::try_build(attributes).expect("failed to run tauri-build");
}
