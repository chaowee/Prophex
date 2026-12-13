use std::path::PathBuf;

use serde::Serialize;
use tauri::AppHandle;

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
        COREWEBVIEW2_PRINT_ORIENTATION_PORTRAIT, ICoreWebView2Environment6, ICoreWebView2_7,
    };
    use webview2_com::PrintToPdfCompletedHandler;
    use windows_core::{Interface, HSTRING};

    use crate::save_export::pick_save_file_path;

    use super::PdfExportResult;

    const MM_PER_INCH: f64 = 25.4;
    const A4_WIDTH_MM: f64 = 210.0;
    const A4_HEIGHT_MM: f64 = 297.0;
    const MARGIN_VERTICAL_MM: f64 = 16.0;
    const MARGIN_HORIZONTAL_MM: f64 = 15.0;
    const PDF_FILTER_SPEC: &str = "PDF (*.pdf)\0*.pdf\0\0";

    type PdfCompletionSender =
        Arc<Mutex<Option<tokio::sync::oneshot::Sender<Result<(), String>>>>>;

    fn finish_tx(tx: &PdfCompletionSender, result: Result<(), String>) {
        if let Ok(mut guard) = tx.lock() {
            if let Some(sender) = guard.take() {
                let _ = sender.send(result);
            }
        }
    }

    /// 通过 Windows 原生保存对话框与 WebView2 `PrintToPdf` 导出纵向 A4 PDF：
    /// 显式锁定 16mm/15mm 页边距、开启背景色并关闭浏览器默认页眉页脚，避免打印弹窗缓存干扰。
    pub async fn export_pdf(
        app: AppHandle,
        default_dir: PathBuf,
        suggested_file_name: String,
    ) -> Result<PdfExportResult, String> {
        let window = app
            .get_webview_window("main")
            .ok_or_else(|| "主窗口不存在。".to_string())?;
        let owner_hwnd_raw = window.hwnd().map(|h| h.0 as isize).unwrap_or(0);
        let initial_url = window.url().ok();

        let selected_path = pick_save_file_path(
            owner_hwnd_raw,
            default_dir,
            suggested_file_name,
            "pdf",
            PDF_FILTER_SPEC,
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
            return Err("保存对话框打开期间页面已跳转，已取消本次 PDF 导出，请返回原页面重试。".to_string());
        }

        let output_path = output_path_buf.to_string_lossy().to_string();
        let (tx, rx) = tokio::sync::oneshot::channel::<Result<(), String>>();
        let shared_tx: PdfCompletionSender = Arc::new(Mutex::new(Some(tx)));
        let tx_for_webview = Arc::clone(&shared_tx);
        let path_for_webview = output_path.clone();

        window
            .with_webview(move |webview| {
                let start_result: Result<(), String> = (|| {
                    let controller = webview.controller();
                    let core_webview = unsafe { controller.CoreWebView2() }
                        .map_err(|e| format!("无法获取 WebView2 内核实例：{e}"))?;
                    let webview7: ICoreWebView2_7 = core_webview
                        .cast()
                        .map_err(|e| format!("当前 WebView2 运行时不支持原生 PDF 导出：{e}"))?;
                    let env6: ICoreWebView2Environment6 = webview
                        .environment()
                        .cast()
                        .map_err(|e| format!("当前 WebView2 环境不支持打印配置：{e}"))?;
                    let settings = unsafe { env6.CreatePrintSettings() }
                        .map_err(|e| format!("创建 PDF 打印参数失败：{e}"))?;

                    unsafe {
                        settings
                            .SetOrientation(COREWEBVIEW2_PRINT_ORIENTATION_PORTRAIT)
                            .map_err(|e| format!("设置 PDF 纵向排布失败：{e}"))?;
                        settings
                            .SetPageWidth(A4_WIDTH_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置 A4 纸宽失败：{e}"))?;
                        settings
                            .SetPageHeight(A4_HEIGHT_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置 A4 纸高失败：{e}"))?;
                        settings
                            .SetMarginTop(MARGIN_VERTICAL_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置上页边距失败：{e}"))?;
                        settings
                            .SetMarginBottom(MARGIN_VERTICAL_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置下页边距失败：{e}"))?;
                        settings
                            .SetMarginLeft(MARGIN_HORIZONTAL_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置左页边距失败：{e}"))?;
                        settings
                            .SetMarginRight(MARGIN_HORIZONTAL_MM / MM_PER_INCH)
                            .map_err(|e| format!("设置右页边距失败：{e}"))?;
                        settings
                            .SetShouldPrintBackgrounds(true)
                            .map_err(|e| format!("启用 PDF 背景着色失败：{e}"))?;
                        settings
                            .SetShouldPrintHeaderAndFooter(false)
                            .map_err(|e| format!("关闭默认页眉页脚失败：{e}"))?;
                    }

                    let tx_for_handler = Arc::clone(&tx_for_webview);
                    let handler = PrintToPdfCompletedHandler::create(Box::new(
                        move |error_code: windows_core::Result<()>,
                              is_successful: bool|
                              -> windows_core::Result<()> {
                            let outcome = match error_code {
                                Ok(()) if is_successful => Ok(()),
                                Ok(()) => Err("WebView2 未能完成 PDF 写入。".to_string()),
                                Err(err) => Err(format!("WebView2 导出 PDF 失败：{err}")),
                            };
                            finish_tx(&tx_for_handler, outcome);
                            Ok(())
                        },
                    ));

                    let path_hstring = HSTRING::from(path_for_webview);
                    unsafe {
                        webview7
                            .PrintToPdf(&path_hstring, Some(&settings), Some(&handler))
                            .map_err(|e| format!("启动 PDF 导出失败：{e}"))?;
                    }
                    Ok(())
                })();

                if let Err(err) = start_result {
                    finish_tx(&tx_for_webview, Err(err));
                }
            })
            .map_err(|e| format!("调度主窗口 WebView2 失败：{e}"))?;

        match tokio::time::timeout(Duration::from_secs(60), rx).await {
            Ok(Ok(Ok(()))) => Ok(PdfExportResult {
                saved: true,
                cancelled: false,
                path: Some(output_path),
            }),
            Ok(Ok(Err(err))) => Err(err),
            Ok(Err(_)) => Err("PDF 导出回调未正常返回。".to_string()),
            Err(_) => Err("PDF 导出超时，请稍后重试。".to_string()),
        }
    }
}

#[cfg(not(target_os = "windows"))]
mod platform {
    use std::path::PathBuf;
    use tauri::AppHandle;

    use super::PdfExportResult;

    pub async fn export_pdf(
        _app: AppHandle,
        _default_dir: PathBuf,
        _suggested_file_name: String,
    ) -> Result<PdfExportResult, String> {
        Err("仅 Windows 桌面端支持原生 PDF 导出。".to_string())
    }
}

pub async fn export_current_page_to_pdf(
    app: AppHandle,
    default_dir: PathBuf,
    suggested_file_name: String,
) -> Result<PdfExportResult, String> {
    platform::export_pdf(app, default_dir, suggested_file_name).await
}
