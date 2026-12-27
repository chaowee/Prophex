use std::path::PathBuf;

use serde::Serialize;
use tauri::AppHandle;

use crate::desktop_copy::Language;
use crate::desktop_error::ErrorPayload;

#[derive(Clone, Debug, Serialize)]
pub struct PdfExportResult {
    pub saved: bool,
    pub cancelled: bool,
    pub path: Option<String>,
}

#[cfg(target_os = "windows")]
mod platform {
    use std::path::PathBuf;
    use std::sync::{Arc, Mutex};
    use std::time::Duration;

    use tauri::{AppHandle, Manager};
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        ICoreWebView2Environment6, ICoreWebView2_7, COREWEBVIEW2_PRINT_ORIENTATION_PORTRAIT,
    };
    use webview2_com::PrintToPdfCompletedHandler;
    use windows_core::{Interface, HSTRING};

    use crate::desktop_copy::{self, Language};
    use crate::desktop_error::ErrorPayload;
    use crate::save_export::pick_save_file_path;

    use super::PdfExportResult;

    const MM_PER_INCH: f64 = 25.4;
    const A4_WIDTH_MM: f64 = 210.0;
    const A4_HEIGHT_MM: f64 = 297.0;
    const MARGIN_VERTICAL_MM: f64 = 16.0;
    const MARGIN_HORIZONTAL_MM: f64 = 15.0;

    type PdfCompletionSender =
        Arc<Mutex<Option<tokio::sync::oneshot::Sender<Result<(), ErrorPayload>>>>>;

    fn finish_tx(tx: &PdfCompletionSender, result: Result<(), ErrorPayload>) {
        if let Ok(mut guard) = tx.lock() {
            if let Some(sender) = guard.take() {
                let _ = sender.send(result);
            }
        }
    }

    fn pdf_filter_spec(language: Language) -> String {
        format!("{}\0*.pdf\0\0", desktop_copy::text(language, "pdf.filter"))
    }

    /// 通过 Windows 原生保存对话框与 WebView2 `PrintToPdf` 导出纵向 A4 PDF：
    /// 显式锁定 16mm/15mm 页边距、开启背景色并关闭浏览器默认页眉页脚，避免打印弹窗缓存干扰。
    pub async fn export_pdf(
        app: AppHandle,
        default_dir: PathBuf,
        suggested_file_name: String,
        language: Language,
    ) -> Result<PdfExportResult, ErrorPayload> {
        let window = app
            .get_webview_window("main")
            .ok_or_else(|| ErrorPayload::new("error.main_window_missing"))?;
        let owner_hwnd_raw = window.hwnd().map(|h| h.0 as isize).unwrap_or(0);
        let initial_url = window.url().ok();

        let selected_path = pick_save_file_path(
            owner_hwnd_raw,
            default_dir,
            suggested_file_name,
            "pdf",
            &pdf_filter_spec(language),
        )
        .await?;

        let Some(output_path_buf) = selected_path else {
            return Ok(PdfExportResult {
                saved: false,
                cancelled: true,
                path: None,
            });
        };

        if initial_url.is_some() && window.url().ok() != initial_url {
            return Err(ErrorPayload::new("error.pdf_page_navigated"));
        }

        let output_path = output_path_buf.to_string_lossy().to_string();
        let (tx, rx) = tokio::sync::oneshot::channel::<Result<(), ErrorPayload>>();
        let shared_tx: PdfCompletionSender = Arc::new(Mutex::new(Some(tx)));
        let tx_for_webview = Arc::clone(&shared_tx);
        let path_for_webview = output_path.clone();

        window
            .with_webview(move |webview| {
                let start_result: Result<(), ErrorPayload> = (|| {
                    let controller = webview.controller();
                    let core_webview = unsafe { controller.CoreWebView2() }.map_err(|error| {
                        ErrorPayload::new("error.pdf_webview").with_text("error", error.to_string())
                    })?;
                    let webview7: ICoreWebView2_7 = core_webview.cast().map_err(|error| {
                        ErrorPayload::new("error.pdf_webview_version")
                            .with_text("error", error.to_string())
                    })?;
                    let env6: ICoreWebView2Environment6 =
                        webview.environment().cast().map_err(|error| {
                            ErrorPayload::new("error.pdf_webview_env")
                                .with_text("error", error.to_string())
                        })?;
                    let settings = unsafe { env6.CreatePrintSettings() }.map_err(|error| {
                        ErrorPayload::new("error.pdf_print_settings")
                            .with_text("error", error.to_string())
                    })?;

                    unsafe {
                        settings
                            .SetOrientation(COREWEBVIEW2_PRINT_ORIENTATION_PORTRAIT)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_orientation")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetPageWidth(A4_WIDTH_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_page_width")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetPageHeight(A4_HEIGHT_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_page_height")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetMarginTop(MARGIN_VERTICAL_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_margin_top")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetMarginBottom(MARGIN_VERTICAL_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_margin_bottom")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetMarginLeft(MARGIN_HORIZONTAL_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_margin_left")
                                    .with_text("error", error.to_string())
                            })?;
                        settings
                            .SetMarginRight(MARGIN_HORIZONTAL_MM / MM_PER_INCH)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_margin_right")
                                    .with_text("error", error.to_string())
                            })?;
                        settings.SetShouldPrintBackgrounds(true).map_err(|error| {
                            ErrorPayload::new("error.pdf_set_backgrounds")
                                .with_text("error", error.to_string())
                        })?;
                        settings
                            .SetShouldPrintHeaderAndFooter(false)
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_set_header_footer")
                                    .with_text("error", error.to_string())
                            })?;
                    }

                    let tx_for_handler = Arc::clone(&tx_for_webview);
                    let handler = PrintToPdfCompletedHandler::create(Box::new(
                        move |error_code: windows_core::Result<()>,
                              is_successful: bool|
                              -> windows_core::Result<()> {
                            let outcome = match error_code {
                                Ok(()) if is_successful => Ok(()),
                                Ok(()) => Err(ErrorPayload::new("error.pdf_write_failed")),
                                Err(error) => Err(ErrorPayload::new("error.pdf_export_failed")
                                    .with_text("error", error.to_string())),
                            };
                            finish_tx(&tx_for_handler, outcome);
                            Ok(())
                        },
                    ));

                    let path_hstring = HSTRING::from(path_for_webview);
                    unsafe {
                        webview7
                            .PrintToPdf(&path_hstring, Some(&settings), Some(&handler))
                            .map_err(|error| {
                                ErrorPayload::new("error.pdf_start_failed")
                                    .with_text("error", error.to_string())
                            })?;
                    }
                    Ok(())
                })();

                if let Err(error) = start_result {
                    finish_tx(&tx_for_webview, Err(error));
                }
            })
            .map_err(|error| {
                ErrorPayload::new("error.pdf_dispatch_failed").with_text("error", error.to_string())
            })?;

        match tokio::time::timeout(Duration::from_secs(60), rx).await {
            Ok(Ok(Ok(()))) => Ok(PdfExportResult {
                saved: true,
                cancelled: false,
                path: Some(output_path),
            }),
            Ok(Ok(Err(error))) => Err(error),
            Ok(Err(_)) => Err(ErrorPayload::new("error.pdf_callback_missing")),
            Err(_) => Err(ErrorPayload::new("error.pdf_timeout")),
        }
    }
}

#[cfg(not(target_os = "windows"))]
mod platform {
    use std::path::PathBuf;
    use tauri::AppHandle;

    use crate::desktop_copy::Language;
    use crate::desktop_error::ErrorPayload;

    use super::PdfExportResult;

    pub async fn export_pdf(
        _app: AppHandle,
        _default_dir: PathBuf,
        _suggested_file_name: String,
        _language: Language,
    ) -> Result<PdfExportResult, ErrorPayload> {
        Err(ErrorPayload::new("error.pdf_unsupported"))
    }
}

pub async fn export_current_page_to_pdf(
    app: AppHandle,
    default_dir: PathBuf,
    suggested_file_name: String,
    language: Language,
) -> Result<PdfExportResult, ErrorPayload> {
    platform::export_pdf(app, default_dir, suggested_file_name, language).await
}
