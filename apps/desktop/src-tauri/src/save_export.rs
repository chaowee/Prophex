use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};
use tauri::AppHandle;

use crate::desktop_copy::{self, Language};
use crate::desktop_error::ErrorPayload;

const MAX_TEXT_EXPORT_BYTES: usize = 32 * 1024 * 1024;
const MAX_TEXT_EXPORT_MB: usize = MAX_TEXT_EXPORT_BYTES / (1024 * 1024);
#[cfg(any(target_os = "windows", test))]
const MAX_FILENAME_STEM_CHARS: usize = 140;

fn app_name() -> &'static str {
    desktop_copy::text(Language::ZhCn, "app.name")
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum TextExportFormat {
    Html,
    Markdown,
}

impl TextExportFormat {
    pub fn extension(self) -> &'static str {
        match self {
            Self::Html => "html",
            Self::Markdown => "md",
        }
    }

    #[cfg(target_os = "windows")]
    fn filter_spec(self, language: Language) -> String {
        match self {
            Self::Html => format!(
                "{}\0*.html\0\0",
                desktop_copy::text(language, "save.filter_html")
            ),
            Self::Markdown => format!(
                "{}\0*.md\0\0",
                desktop_copy::text(language, "save.filter_markdown")
            ),
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct SaveExportResult {
    pub saved: bool,
    pub cancelled: bool,
    pub path: Option<String>,
}

#[cfg(any(target_os = "windows", test))]
fn is_windows_reserved_device_name(stem: &str) -> bool {
    let base = stem.split('.').next().unwrap_or(stem).trim_end();
    let upper = base.to_ascii_uppercase();
    matches!(
        upper.as_str(),
        "CON"
            | "PRN"
            | "AUX"
            | "NUL"
            | "COM1"
            | "COM2"
            | "COM3"
            | "COM4"
            | "COM5"
            | "COM6"
            | "COM7"
            | "COM8"
            | "COM9"
            | "LPT1"
            | "LPT2"
            | "LPT3"
            | "LPT4"
            | "LPT5"
            | "LPT6"
            | "LPT7"
            | "LPT8"
            | "LPT9"
    )
}

#[cfg(any(target_os = "windows", test))]
pub fn sanitize_export_file_name(raw: &str, expected_ext: &str) -> String {
    let cleaned: String = raw
        .trim()
        .chars()
        .filter(|c| {
            !matches!(c, '\\' | '/' | ':' | '*' | '?' | '"' | '<' | '>' | '|') && !c.is_control()
        })
        .collect();
    let trimmed = cleaned
        .trim()
        .trim_start_matches('.')
        .trim_end_matches(['.', ' ']);
    if trimmed.is_empty() {
        return format!("{}.{expected_ext}", app_name());
    }

    let suffix = format!(".{expected_ext}");
    let stem_raw = if trimmed
        .to_ascii_lowercase()
        .ends_with(&suffix.to_ascii_lowercase())
    {
        &trimmed[..trimmed.len() - suffix.len()]
    } else {
        trimmed
    };
    let stem_clean = stem_raw.trim().trim_end_matches(['.', ' ']);
    if stem_clean.is_empty() {
        return format!("{}.{expected_ext}", app_name());
    }
    let truncated: String = stem_clean.chars().take(MAX_FILENAME_STEM_CHARS).collect();
    let safe_stem = truncated.trim_end_matches(['.', ' ']);
    let safe_stem = if safe_stem.is_empty() {
        app_name().to_string()
    } else if is_windows_reserved_device_name(safe_stem) {
        format!("{}_{safe_stem}", app_name())
    } else {
        safe_stem.to_string()
    };
    format!("{safe_stem}.{expected_ext}")
}

#[cfg(any(target_os = "windows", test))]
fn ensure_path_extension(path: PathBuf, expected_ext: &str) -> PathBuf {
    let missing_ext = match path.extension() {
        None => true,
        Some(ext) => ext.is_empty(),
    };
    if missing_ext {
        let raw = path.to_string_lossy();
        let trimmed = raw.trim_end_matches('.');
        return PathBuf::from(format!("{trimmed}.{expected_ext}"));
    }
    path
}

#[cfg(any(target_os = "windows", test))]
fn normalize_win32_dialog_dir(dir: &Path) -> String {
    let raw = dir.to_string_lossy();
    let stripped = raw.strip_prefix(r"\\?\").unwrap_or(&raw);
    stripped.replace('/', "\\")
}

/// 解析保存对话框的初始目录：优先复用用户上次手动选择的现存目录，否则回退默认便携 `data/exports/`。
pub fn resolve_export_initial_dir(state_file: &Path, fallback_dir: &Path) -> PathBuf {
    if let Ok(raw) = std::fs::read_to_string(state_file) {
        let trimmed = raw.trim();
        if !trimmed.is_empty() {
            let candidate = PathBuf::from(trimmed);
            if candidate.is_absolute() && candidate.is_dir() {
                return candidate;
            }
        }
    }
    fallback_dir.to_path_buf()
}

/// 在文件成功落盘后记录其所在目录（尽力持久化，写入偏好失败绝不阻断导出成功结果）。
pub fn remember_export_dir(state_file: &Path, saved_file_path: &Path) {
    let Some(parent) = saved_file_path.parent() else {
        return;
    };
    if parent.as_os_str().is_empty() || !parent.is_dir() {
        return;
    }
    if let Some(state_parent) = state_file.parent() {
        if !state_parent.as_os_str().is_empty() {
            let _ = std::fs::create_dir_all(state_parent);
        }
    }
    let raw = parent.to_string_lossy();
    let normalized = raw.strip_prefix(r"\\?\").unwrap_or(&raw).trim();
    if !normalized.is_empty() {
        let _ = std::fs::write(state_file, normalized.as_bytes());
    }
}

#[cfg(target_os = "windows")]
mod platform {
    use std::fs;
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicBool, Ordering};

    use windows_sys::Win32::Foundation::HWND;
    use windows_sys::Win32::System::Com::{CoInitialize, CoUninitialize};
    use windows_sys::Win32::UI::Controls::Dialogs::{
        CommDlgExtendedError, GetSaveFileNameW, OFN_EXPLORER, OFN_HIDEREADONLY, OFN_NOCHANGEDIR,
        OFN_NOREADONLYRETURN, OFN_OVERWRITEPROMPT, OFN_PATHMUSTEXIST, OPENFILENAMEW,
    };

    use super::{ensure_path_extension, normalize_win32_dialog_dir, sanitize_export_file_name};
    use crate::desktop_error::ErrorPayload;

    static SAVE_DIALOG_OPEN: AtomicBool = AtomicBool::new(false);

    struct DialogLockGuard;

    impl Drop for DialogLockGuard {
        fn drop(&mut self) {
            SAVE_DIALOG_OPEN.store(false, Ordering::SeqCst);
        }
    }

    struct ComStaGuard {
        initialized: bool,
    }

    impl ComStaGuard {
        fn enter() -> Self {
            let hr = unsafe { CoInitialize(std::ptr::null()) };
            Self {
                initialized: hr >= 0,
            }
        }
    }

    impl Drop for ComStaGuard {
        fn drop(&mut self) {
            if self.initialized {
                unsafe {
                    CoUninitialize();
                }
            }
        }
    }

    fn pick_save_path_blocking(
        owner_hwnd_raw: isize,
        default_dir: &Path,
        suggested_file_name: &str,
        expected_ext: &'static str,
        filter_spec: &str,
    ) -> Result<Option<PathBuf>, ErrorPayload> {
        let _com = ComStaGuard::enter();
        let _ = fs::create_dir_all(default_dir);

        let safe_name = sanitize_export_file_name(suggested_file_name, expected_ext);
        let mut file_buf = vec![0u16; 32_768];
        let normalized_dir = if default_dir.is_dir() {
            Some(normalize_win32_dialog_dir(default_dir))
        } else {
            None
        };
        let initial_target = match &normalized_dir {
            Some(dir) => format!("{}\\{safe_name}", dir.trim_end_matches('\\')),
            None => safe_name.clone(),
        };
        let initial_utf16: Vec<u16> = initial_target.encode_utf16().collect();
        // GetSaveFileNameW 在 lpstrFile 初始路径超过 MAX_PATH(260) 时返回 FNERR_INVALIDFILENAME(0x3002)。
        if initial_utf16.len() < 260 && initial_utf16.len() < file_buf.len() {
            file_buf[..initial_utf16.len()].copy_from_slice(&initial_utf16);
        } else {
            let name_utf16: Vec<u16> = safe_name.encode_utf16().collect();
            if name_utf16.len() < file_buf.len() {
                file_buf[..name_utf16.len()].copy_from_slice(&name_utf16);
            }
        }

        let initial_dir_utf16: Option<Vec<u16>> =
            normalized_dir.map(|dir| dir.encode_utf16().chain(std::iter::once(0)).collect());
        let filter: Vec<u16> = filter_spec.encode_utf16().collect();
        let def_ext: Vec<u16> = format!("{expected_ext}\0").encode_utf16().collect();

        let mut ofn: OPENFILENAMEW = unsafe { std::mem::zeroed() };
        ofn.lStructSize = std::mem::size_of::<OPENFILENAMEW>() as u32;
        ofn.hwndOwner = owner_hwnd_raw as HWND;
        ofn.lpstrFilter = filter.as_ptr();
        ofn.nFilterIndex = 1;
        ofn.lpstrFile = file_buf.as_mut_ptr();
        ofn.nMaxFile = file_buf.len() as u32;
        if let Some(dir_w) = &initial_dir_utf16 {
            ofn.lpstrInitialDir = dir_w.as_ptr();
        }
        ofn.lpstrDefExt = def_ext.as_ptr();
        ofn.Flags = OFN_OVERWRITEPROMPT
            | OFN_PATHMUSTEXIST
            | OFN_NOCHANGEDIR
            | OFN_EXPLORER
            | OFN_NOREADONLYRETURN
            | OFN_HIDEREADONLY;

        let ok = unsafe { GetSaveFileNameW(&mut ofn) };
        if ok == 0 {
            let err_code = unsafe { CommDlgExtendedError() };
            if err_code == 0 {
                return Ok(None);
            }
            return Err(ErrorPayload::new("error.save_dialog_open_failed")
                .with_text("code", format!("{err_code:04X}")));
        }

        let nul_pos = file_buf
            .iter()
            .position(|&c| c == 0)
            .unwrap_or(file_buf.len());
        let chosen = String::from_utf16_lossy(&file_buf[..nul_pos]);
        if chosen.is_empty() {
            return Ok(None);
        }
        Ok(Some(ensure_path_extension(
            PathBuf::from(chosen),
            expected_ext,
        )))
    }

    /// 在独立短生命周期 COM STA 线程中弹出 Windows 原生保存对话框，避免污染 Tokio 阻塞线程池的 COM 模式。
    pub async fn pick_save_file_path(
        owner_hwnd_raw: isize,
        default_dir: PathBuf,
        suggested_file_name: String,
        expected_ext: &'static str,
        filter_spec: &str,
    ) -> Result<Option<PathBuf>, ErrorPayload> {
        if SAVE_DIALOG_OPEN.swap(true, Ordering::SeqCst) {
            return Err(ErrorPayload::new("error.save_dialog_busy"));
        }
        let (tx, rx) = tokio::sync::oneshot::channel::<Result<Option<PathBuf>, ErrorPayload>>();
        let filter_spec = filter_spec.to_string();
        let spawn_res = std::thread::Builder::new()
            .name("prophex-save-dialog".to_string())
            .spawn(move || {
                let _lock_guard = DialogLockGuard;
                let outcome = pick_save_path_blocking(
                    owner_hwnd_raw,
                    &default_dir,
                    &suggested_file_name,
                    expected_ext,
                    &filter_spec,
                );
                let _ = tx.send(outcome);
            });
        if let Err(error) = spawn_res {
            SAVE_DIALOG_OPEN.store(false, Ordering::SeqCst);
            return Err(ErrorPayload::new("error.save_dialog_thread_spawn")
                .with_text("error", error.to_string()));
        }
        rx.await
            .map_err(|_| ErrorPayload::new("error.save_dialog_thread_interrupted"))?
    }
}

#[cfg(not(target_os = "windows"))]
mod platform {
    use std::path::PathBuf;

    use crate::desktop_error::ErrorPayload;

    pub async fn pick_save_file_path(
        _owner_hwnd_raw: isize,
        _default_dir: PathBuf,
        _suggested_file_name: String,
        _expected_ext: &'static str,
        _filter_spec: &str,
    ) -> Result<Option<PathBuf>, ErrorPayload> {
        Err(ErrorPayload::new("error.save_dialog_unsupported"))
    }
}

pub async fn pick_save_file_path(
    owner_hwnd_raw: isize,
    default_dir: PathBuf,
    suggested_file_name: String,
    expected_ext: &'static str,
    filter_spec: &str,
) -> Result<Option<PathBuf>, ErrorPayload> {
    platform::pick_save_file_path(
        owner_hwnd_raw,
        default_dir,
        suggested_file_name,
        expected_ext,
        filter_spec,
    )
    .await
}

pub async fn save_text_export(
    app: AppHandle,
    default_dir: PathBuf,
    suggested_file_name: String,
    contents: String,
    format: TextExportFormat,
    language: Language,
) -> Result<SaveExportResult, ErrorPayload> {
    if contents.len() > MAX_TEXT_EXPORT_BYTES {
        return Err(ErrorPayload::new("error.export_too_large")
            .with_text("max_mb", MAX_TEXT_EXPORT_MB.to_string()));
    }

    #[cfg(target_os = "windows")]
    let (owner_hwnd_raw, filter_spec) = {
        use tauri::Manager;
        let window = app
            .get_webview_window("main")
            .ok_or_else(|| ErrorPayload::new("error.main_window_missing"))?;
        let hwnd = window.hwnd().map(|h| h.0 as isize).unwrap_or(0);
        (hwnd, format.filter_spec(language))
    };
    #[cfg(not(target_os = "windows"))]
    let (owner_hwnd_raw, filter_spec) = {
        let _ = app;
        let _ = language;
        (0isize, String::new())
    };

    let selected = pick_save_file_path(
        owner_hwnd_raw,
        default_dir,
        suggested_file_name,
        format.extension(),
        &filter_spec,
    )
    .await?;

    let Some(output_path) = selected else {
        return Ok(SaveExportResult {
            saved: false,
            cancelled: true,
            path: None,
        });
    };

    let write_path = output_path.clone();
    tokio::task::spawn_blocking(move || write_utf8_file(&write_path, &contents))
        .await
        .map_err(|error| {
            ErrorPayload::new("error.export_task_failed").with_text("error", error.to_string())
        })??;

    Ok(SaveExportResult {
        saved: true,
        cancelled: false,
        path: Some(output_path.to_string_lossy().to_string()),
    })
}

fn write_utf8_file(path: &Path, contents: &str) -> Result<(), ErrorPayload> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent).map_err(|error| {
                ErrorPayload::new("error.export_create_parent")
                    .with_text("path", parent.display().to_string())
                    .with_text("error", error.to_string())
            })?;
        }
    }
    std::fs::write(path, contents.as_bytes()).map_err(|error| {
        ErrorPayload::new("error.export_write")
            .with_text("path", path.display().to_string())
            .with_text("error", error.to_string())
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn sanitizes_export_file_names_and_blocks_reserved_device_names() {
        assert_eq!(
            sanitize_export_file_name("Prophex_PX-TA-20261211-001_BTCUSDT", "html"),
            "Prophex_PX-TA-20261211-001_BTCUSDT.html"
        );
        assert_eq!(
            sanitize_export_file_name("  bad:name/with*?chars.HTML  ", "html"),
            "badnamewithchars.html"
        );
        assert_eq!(sanitize_export_file_name("   ...   ", "md"), "Prophex.md");
        assert_eq!(sanitize_export_file_name("CON", "html"), "Prophex_CON.html");
        assert_eq!(
            sanitize_export_file_name("CON .txt", "html"),
            "Prophex_CON .txt.html"
        );
        assert_eq!(
            sanitize_export_file_name("nul.txt", "md"),
            "Prophex_nul.txt.md"
        );
        assert_eq!(sanitize_export_file_name("COM1", "pdf"), "Prophex_COM1.pdf");
    }

    #[test]
    fn truncates_long_multibyte_names_on_char_boundary() {
        let long_name = "中".repeat(200);
        let sanitized = sanitize_export_file_name(&long_name, "html");
        assert!(sanitized.ends_with(".html"));
        let stem = sanitized.trim_end_matches(".html");
        assert_eq!(stem.chars().count(), MAX_FILENAME_STEM_CHARS);
    }

    #[test]
    fn ensure_path_extension_only_appends_when_missing() {
        assert_eq!(
            ensure_path_extension(PathBuf::from("C:\\exports\\report"), "html"),
            PathBuf::from("C:\\exports\\report.html")
        );
        assert_eq!(
            ensure_path_extension(PathBuf::from("C:\\exports\\report.html"), "html"),
            PathBuf::from("C:\\exports\\report.html")
        );
        assert_eq!(
            ensure_path_extension(PathBuf::from("C:\\exports\\report."), "html"),
            PathBuf::from("C:\\exports\\report.html")
        );
        assert_eq!(
            normalize_win32_dialog_dir(Path::new(r"\\?\D:/Prophex/data/exports")),
            r"D:\Prophex\data\exports"
        );
    }

    #[test]
    fn write_utf8_file_creates_parent_and_writes_without_bom() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "prophex-save-export-test-{}-{nanos}",
            std::process::id()
        ));
        let target = dir.join("nested").join("memo.md");
        write_utf8_file(&target, "# 策略备忘录\n").expect("write utf8 export");
        let bytes = std::fs::read(&target).expect("read written export");
        assert!(!bytes.starts_with(&[0xEF, 0xBB, 0xBF]));
        assert_eq!(
            String::from_utf8(bytes).expect("valid utf8"),
            "# 策略备忘录\n"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn remembers_and_restores_last_export_dir_with_fallback() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let root = std::env::temp_dir().join(format!(
            "prophex-last-export-dir-test-{}-{nanos}",
            std::process::id()
        ));
        let fallback = root.join("exports");
        let custom = root.join("custom-folder");
        let state_file = root.join("last-export-dir.txt");
        std::fs::create_dir_all(&fallback).expect("create fallback dir");
        std::fs::create_dir_all(&custom).expect("create custom dir");

        assert_eq!(resolve_export_initial_dir(&state_file, &fallback), fallback);

        let saved_file = custom.join("Prophex_PX-TA.pdf");
        remember_export_dir(&state_file, &saved_file);
        assert_eq!(resolve_export_initial_dir(&state_file, &fallback), custom);

        std::fs::remove_dir_all(&custom).expect("remove custom dir");
        assert_eq!(resolve_export_initial_dir(&state_file, &fallback), fallback);

        let _ = std::fs::remove_dir_all(&root);
    }
}
