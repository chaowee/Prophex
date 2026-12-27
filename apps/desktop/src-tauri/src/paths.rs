use std::fs;
use std::path::{Path, PathBuf};

use crate::desktop_error::ErrorPayload;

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
    pub fn resolve() -> Result<Self, ErrorPayload> {
        let exe_path = std::env::current_exe().map_err(|error| {
            ErrorPayload::new("error.current_exe_path").with_text("error", error.to_string())
        })?;
        let exe_dir = exe_path
            .parent()
            .ok_or_else(|| ErrorPayload::new("error.exe_dir"))?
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

        // 开发态回退只由显式环境变量开启；发布版默认不向上搜索仓库结构。
        let explicit_root = std::env::var("PROPHEX_APP_ROOT").ok();
        let repo_root = find_repo_root(explicit_root.as_deref()).ok_or_else(|| {
            ErrorPayload::new("error.runtime_bundle_missing")
                .with_text("path", portable_python.display().to_string())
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

    pub fn exports_dir(&self) -> PathBuf {
        self.data_dir.join("exports")
    }

    pub fn last_export_dir_file(&self) -> PathBuf {
        self.data_dir.join("last-export-dir.txt")
    }

    pub fn ensure_ready(&self) -> Result<(), ErrorPayload> {
        if !self.python_exe.is_file() {
            return Err(ErrorPayload::new("error.python_missing")
                .with_text("path", self.python_exe.display().to_string()));
        }
        if !self.web_dist.join("index.html").is_file() || !self.web_dist.join("assets").is_dir() {
            return Err(ErrorPayload::new("error.web_dist_missing")
                .with_text("path", self.web_dist.display().to_string()));
        }
        fs::create_dir_all(&self.data_dir).map_err(|error| {
            ErrorPayload::new("error.data_dir_create")
                .with_text("path", self.data_dir.display().to_string())
                .with_text("error", error.to_string())
        })?;
        fs::create_dir_all(&self.webview_dir).map_err(|error| {
            ErrorPayload::new("error.webview_dir_create")
                .with_text("path", self.webview_dir.display().to_string())
                .with_text("error", error.to_string())
        })?;
        let probe = self.data_dir.join(".desktop-write-probe");
        fs::write(&probe, b"ok").map_err(|error| {
            ErrorPayload::new("error.data_dir_not_writable")
                .with_text("path", self.data_dir.display().to_string())
                .with_text("error", error.to_string())
        })?;
        let _ = fs::remove_file(&probe);
        let exports_dir = self.exports_dir();
        fs::create_dir_all(&exports_dir).map_err(|error| {
            ErrorPayload::new("error.exports_dir_create")
                .with_text("path", exports_dir.display().to_string())
                .with_text("error", error.to_string())
        })?;
        Ok(())
    }

    /// 校验数据与 WebView 缓存目录是否可写；不可写时返回临时回退缓存目录与结构化错误，
    /// 确保窗口仍能打开并向用户呈现引导错误页，而不是在创建 WebView 阶段静默崩溃。
    pub fn prepare_bootstrap_webview_dir(&self) -> (PathBuf, Option<ErrorPayload>) {
        let writable = fs::create_dir_all(&self.data_dir).is_ok()
            && fs::create_dir_all(&self.webview_dir).is_ok()
            && {
                let probe = self.webview_dir.join(".webview-write-probe");
                let ok = fs::write(&probe, b"ok").is_ok();
                let _ = fs::remove_file(&probe);
                ok
            };
        if writable {
            return (self.webview_dir.clone(), None);
        }
        let fallback_dir = std::env::temp_dir()
            .join("prophex-bootstrap-webview")
            .join(format!("pid-{}", std::process::id()));
        let _ = fs::create_dir_all(&fallback_dir);
        let reason = match self.ensure_ready() {
            Err(error) => error,
            Ok(()) => ErrorPayload::new("error.webview_dir_not_writable")
                .with_text("path", self.webview_dir.display().to_string()),
        };
        (fallback_dir, Some(reason))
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
            let candidate = PathBuf::from(trimmed);
            if candidate.is_absolute() {
                return candidate;
            }
            if let Ok(cwd) = std::env::current_dir() {
                return cwd.join(candidate);
            }
            return default_dir.parent().unwrap_or(default_dir).join(candidate);
        }
    }
    default_dir.to_path_buf()
}

fn find_repo_root(explicit_root: Option<&str>) -> Option<PathBuf> {
    let raw = explicit_root?.trim();
    if raw.is_empty() {
        return None;
    }
    let candidate = PathBuf::from(raw);
    if candidate.join("apps").join("gateway").join("src").is_dir()
        && candidate.join("apps").join("web").is_dir()
    {
        return Some(candidate);
    }
    None
}

#[cfg(test)]
mod tests {
    use super::find_repo_root;
    use std::fs;
    use std::path::PathBuf;

    fn fake_repo(tag: &str) -> PathBuf {
        let root = std::env::temp_dir().join(format!("prophex-paths-{tag}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        fs::create_dir_all(root.join("apps").join("gateway").join("src")).unwrap();
        fs::create_dir_all(root.join("apps").join("web")).unwrap();
        root
    }

    #[test]
    fn repo_root_is_only_resolved_from_an_explicit_environment_value() {
        let root = fake_repo("explicit");
        assert_eq!(find_repo_root(None), None);
        assert_eq!(find_repo_root(Some("")), None);
        assert_eq!(
            find_repo_root(Some(root.to_str().unwrap())),
            Some(root.clone())
        );
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn parent_directories_are_not_searched_implicitly() {
        let root = fake_repo("parent");
        let nested = root.join("target").join("debug");
        fs::create_dir_all(&nested).unwrap();
        assert_eq!(find_repo_root(Some(nested.to_str().unwrap())), None);
        let _ = fs::remove_dir_all(root);
    }
}
