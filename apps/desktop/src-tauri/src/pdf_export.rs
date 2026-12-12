use serde::Serialize;
use tauri::AppHandle;

#[derive(Clone, Debug, Serialize)]
pub struct PdfExportResult {
    pub saved: bool,
    pub cancelled: bool,
    pub path: Option<String>,
}

#[cfg(any(target_os = "windows", test))]
fn sanitize_pdf_file_name(raw: &str) -> String {
    let cleaned: String = raw
        .trim()
        .chars()
        .filter(|c| {
            !matches!(c, '\\' | '/' | ':' | '*' | '?' | '"' | '<' | '>' | '|') && !c.is_control()
        })
        .collect();
    let trimmed = cleaned.trim().trim_matches('.');
    if trimmed.is_empty() {
        return "Prophex.pdf".to_string();
    }
    if trimmed.to_ascii_lowercase().ends_with(".pdf") {
        trimmed.to_string()
    } else {
        format!("{trimmed}.pdf")
    }
}

#[cfg(target_os = "windows")]
mod platform {
    use std::sync::{Arc, Mutex};
    use std::time::Duration;

    use tauri::{AppHandle, Manager};
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        COREWEBVIEW2_PRINT_ORIENTATION_PORTRAIT, ICoreWebView2Environment6, ICoreWebView2_7,
    };
    use webview2_com::PrintToPdfCompletedHandler;
    use windows_core::{Interface, HSTRING};
    use windows_sys::Win32::Foundation::HWND;
    use windows_sys::Win32::UI::Controls::Dialogs::{
        GetSaveFileNameW, OFN_EXPLORER, OFN_NOCHANGEDIR, OFN_OVERWRITEPROMPT, OFN_PATHMUSTEXIST,
        OPENFILENAMEW,
    };

    use super::{sanitize_pdf_file_name, PdfExportResult};

    const MM_PER_INCH: f64 = 25.4;
    const A4_WIDTH_MM: f64 = 210.0;
    const A4_HEIGHT_MM: f64 = 297.0;
    const MARGIN_VERTICAL_MM: f64 = 16.0;
    const MARGIN_HORIZONTAL_MM: f64 = 15.0;

    fn pick_pdf_save_path(owner_hwnd_raw: isize, suggested_file_name: &str) -> Option<String> {
        let safe_name = sanitize_pdf_file_name(suggested_file_name);
        let initial_utf16: Vec<u16> = safe_name.encode_utf16().collect();
        let mut file_buf = vec![0u16; 4096];
        let copy_len = initial_utf16.len().min(file_buf.len() - 1);
        file_buf[..copy_len].copy_from_slice(&initial_utf16[..copy_len]);

        // Win32 保存对话框过滤器要求双 NUL 结尾。
        let filter: Vec<u16> = "PDF (*.pdf)\0*.pdf\0\0".encode_utf16().collect();
        let def_ext: Vec<u16> = "pdf\0".encode_utf16().collect();

        let mut ofn: OPENFILENAMEW = unsafe { std::mem::zeroed() };
        ofn.lStructSize = std::mem::size_of::<OPENFILENAMEW>() as u32;
        ofn.hwndOwner = owner_hwnd_raw as HWND;
        ofn.lpstrFilter = filter.as_ptr();
        ofn.nFilterIndex = 1;
        ofn.lpstrFile = file_buf.as_mut_ptr();
        ofn.nMaxFile = file_buf.len() as u32;
        ofn.lpstrDefExt = def_ext.as_ptr();
        ofn.Flags = OFN_OVERWRITEPROMPT | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_EXPLORER;

        let ok = unsafe { GetSaveFileNameW(&mut ofn) };
        if ok == 0 {
            return None;
        }
        let nul_pos = file_buf
            .iter()
            .position(|&c| c == 0)
            .unwrap_or(file_buf.len());
        let chosen = String::from_utf16_lossy(&file_buf[..nul_pos])
            .trim()
            .to_string();
        if chosen.is_empty() {
            None
        } else {
            Some(chosen)
        }
    }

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
        suggested_file_name: String,
    ) -> Result<PdfExportResult, String> {
        let window = app
            .get_webview_window("main")
            .ok_or_else(|| "主窗口不存在。".to_string())?;
        let owner_hwnd_raw = window.hwnd().map(|h| h.0 as isize).unwrap_or(0);

        let selected_path = tokio::task::spawn_blocking(move || {
            pick_pdf_save_path(owner_hwnd_raw, &suggested_file_name)
        })
        .await
        .map_err(|e| format!("保存文件对话框执行失败：{e}"))?;

        let Some(output_path) = selected_path else {
            return Ok(PdfExportResult {
                saved: false,
                cancelled: true,
                path: None,
            });
        };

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
    use tauri::AppHandle;

    use super::PdfExportResult;

    pub async fn export_pdf(
        _app: AppHandle,
        _suggested_file_name: String,
    ) -> Result<PdfExportResult, String> {
        Err("仅 Windows 桌面端支持原生 PDF 导出。".to_string())
    }
}

pub async fn export_current_page_to_pdf(
    app: AppHandle,
    suggested_file_name: String,
) -> Result<PdfExportResult, String> {
    platform::export_pdf(app, suggested_file_name).await
}

#[cfg(test)]
mod tests {
    use super::sanitize_pdf_file_name;

    #[test]
    fn sanitizes_pdf_file_name_and_appends_extension() {
        assert_eq!(
            sanitize_pdf_file_name("Prophex_PX-TA-20261211-001_BTCUSDT"),
            "Prophex_PX-TA-20261211-001_BTCUSDT.pdf"
        );
        assert_eq!(
            sanitize_pdf_file_name("  bad:name/with*?chars.PDF  "),
            "badnamewithchars.PDF"
        );
        assert_eq!(sanitize_pdf_file_name("   ...   "), "Prophex.pdf");
    }
}
