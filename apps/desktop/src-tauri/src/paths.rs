use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct DesktopPaths {
    pub app_root: PathBuf,
    pub python_exe: PathBuf,
    pub web_dist: PathBuf,
    pub gateway_src: Option<PathBuf>,
    pub data_dir: PathBuf,
    pub webview_dir: PathBuf,
    pub toast_icon_file: PathBuf,
}

impl DesktopPaths {
    pub fn resolve() -> Result<Self, String> {
        let exe_path =
            std::env::current_exe().map_err(|e| format!("无法定位当前程序路径：{e}"))?;
        let exe_dir = exe_path
            .parent()
            .ok_or_else(|| "无法解析当前程序所在目录。".to_string())?
            .to_path_buf();

        // 优先检测便携包布局：<exe_dir>/app/python/python.exe 与 <exe_dir>/app/web/index.html
        let portable_python = exe_dir.join("app").join("python").join("python.exe");
        let portable_web = exe_dir.join("app").join("web");
        if portable_python.is_file() {
            let data_dir = resolve_data_dir(&exe_dir.join("data"));
            let webview_dir = data_dir.join("webview");
            let toast_icon_file = data_dir.join("prophex-icon.png");
            return Ok(Self {
                app_root: exe_dir,
                python_exe: portable_python,
                web_dist: portable_web,
                gateway_src: None,
                data_dir,
                webview_dir,
                toast_icon_file,
            });
        }

        // 开发态回退：向上查找仓库根目录（含 apps/gateway/src 与 apps/web）
        let repo_root = find_repo_root(&exe_dir).ok_or_else(|| {
            format!(
                "未找到内嵌运行环境（{}）。请重新解压完整的 Prophex 便携压缩包后再启动。",
                portable_python.display()
            )
        })?;

        let dev_python = repo_root
            .join(".runtime")
            .join("python")
            .join("windows-x64")
            .join("venv")
            .join("Scripts")
            .join("python.exe");
        let dev_web = repo_root.join("apps").join("web").join("dist");
        let data_dir = resolve_data_dir(&repo_root.join(".runtime").join("local-state"));
        let webview_dir = data_dir.join("webview");
        let toast_icon_file = data_dir.join("prophex-icon.png");

        Ok(Self {
            app_root: repo_root.clone(),
            python_exe: dev_python,
            web_dist: dev_web,
            gateway_src: Some(repo_root.join("apps").join("gateway").join("src")),
            data_dir,
            webview_dir,
            toast_icon_file,
        })
    }

    pub fn ensure_ready(&self) -> Result<(), String> {
        if !self.python_exe.is_file() {
            return Err(format!(
                "缺少 Python 运行时：{}。请确认解压完整后再启动。",
                self.python_exe.display()
            ));
        }
        if !self.web_dist.join("index.html").is_file() || !self.web_dist.join("assets").is_dir() {
            return Err(format!(
                "缺少前端界面资源：{}。请确认 app/web 目录完整。",
                self.web_dist.display()
            ));
        }
        fs::create_dir_all(&self.data_dir).map_err(|e| {
            format!(
                "无法创建数据目录（{}）：{e}。请不要将 Prophex 解压在 Program Files 等受系统保护的只读目录中，建议移至桌面或 D:\\Prophex 后重试。",
                self.data_dir.display()
            )
        })?;
        fs::create_dir_all(&self.webview_dir).map_err(|e| {
            format!(
                "无法创建浏览器缓存目录（{}）：{e}。",
                self.webview_dir.display()
            )
        })?;
        let probe = self.data_dir.join(".desktop-write-probe");
        fs::write(&probe, b"ok").map_err(|e| {
            format!(
                "数据目录不可写（{}）：{e}。请将 Prophex 文件夹移至当前用户可写目录后再启动。",
                self.data_dir.display()
            )
        })?;
        let _ = fs::remove_file(&probe);
        Ok(())
    }

    pub fn ensure_toast_icon(&self, icon_png_bytes: &[u8]) -> Option<PathBuf> {
        if self.toast_icon_file.is_file() {
            return Some(self.toast_icon_file.clone());
        }
        if fs::create_dir_all(&self.data_dir).is_ok()
            && fs::write(&self.toast_icon_file, icon_png_bytes).is_ok()
        {
            return Some(self.toast_icon_file.clone());
        }
        None
    }
}

fn resolve_data_dir(default_dir: &Path) -> PathBuf {
    if let Ok(raw) = std::env::var("PROPHEX_STATE_DIR") {
        let trimmed = raw.trim();
        if !trimmed.is_empty() {
            return PathBuf::from(trimmed);
        }
    }
    default_dir.to_path_buf()
}

fn find_repo_root(start: &Path) -> Option<PathBuf> {
    if let Ok(raw) = std::env::var("PROPHEX_APP_ROOT") {
        let candidate = PathBuf::from(raw.trim());
        if candidate.join("apps").join("gateway").join("src").is_dir() {
            return Some(candidate);
        }
    }
    let mut cursor = Some(start);
    while let Some(dir) = cursor {
        if dir.join("apps").join("gateway").join("src").is_dir()
            && dir.join("apps").join("web").is_dir()
        {
            return Some(dir.to_path_buf());
        }
        cursor = dir.parent();
    }
    None
}
