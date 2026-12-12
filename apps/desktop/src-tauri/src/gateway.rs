use std::fs::{self, OpenOptions};
use std::io::{Read, Seek, SeekFrom};
use std::net::TcpListener;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::paths::DesktopPaths;

const DEFAULT_PORT: u16 = 18432;
const MAX_PORT_CANDIDATES: u16 = 10;
const MAX_RESTARTS: u8 = 3;
const RESTART_BACKOFF_SECS: [u64; 3] = [2, 4, 8];
const STABLE_UPTIME_SECS: u64 = 60;
const LOG_MAX_BYTES: u64 = 10 * 1024 * 1024;
const LOG_TAIL_MAX_BYTES: u64 = 64 * 1024;

pub type WatchdogExhaustedCallback = Arc<dyn Fn(String) + Send + Sync>;

#[derive(Clone, Debug)]
pub struct GatewayConnection {
    pub port: u16,
    pub base_url: String,
    pub token: String,
}

#[cfg(target_os = "windows")]
struct JobObject {
    handle: windows_sys::Win32::Foundation::HANDLE,
}

#[cfg(target_os = "windows")]
unsafe impl Send for JobObject {}
#[cfg(target_os = "windows")]
unsafe impl Sync for JobObject {}

#[cfg(target_os = "windows")]
impl JobObject {
    fn create() -> Option<Self> {
        use windows_sys::Win32::Foundation::CloseHandle;
        use windows_sys::Win32::System::JobObjects::{
            CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        };
        unsafe {
            let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if handle.is_null() {
                return None;
            }
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let ok = SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const std::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            if ok == 0 {
                CloseHandle(handle);
                return None;
            }
            Some(Self { handle })
        }
    }

    fn assign(&self, child: &Child) {
        use std::os::windows::io::AsRawHandle;
        use windows_sys::Win32::System::JobObjects::AssignProcessToJobObject;
        unsafe {
            let _ = AssignProcessToJobObject(self.handle, child.as_raw_handle());
        }
    }
}

#[cfg(target_os = "windows")]
impl Drop for JobObject {
    fn drop(&mut self) {
        use windows_sys::Win32::Foundation::CloseHandle;
        unsafe {
            if !self.handle.is_null() {
                CloseHandle(self.handle);
            }
        }
    }
}

struct ManagedChild {
    child: Option<Child>,
    #[cfg(target_os = "windows")]
    job: Option<JobObject>,
}

pub struct GatewayManager {
    paths: DesktopPaths,
    inner: Mutex<ManagedChild>,
    connection: Mutex<Option<GatewayConnection>>,
    on_watchdog_exhausted: Mutex<Option<WatchdogExhaustedCallback>>,
    shutting_down: AtomicBool,
    watchdog_started: AtomicBool,
}

impl GatewayManager {
    pub fn new(paths: DesktopPaths) -> Self {
        Self {
            paths,
            inner: Mutex::new(ManagedChild {
                child: None,
                #[cfg(target_os = "windows")]
                job: None,
            }),
            connection: Mutex::new(None),
            on_watchdog_exhausted: Mutex::new(None),
            shutting_down: AtomicBool::new(false),
            watchdog_started: AtomicBool::new(false),
        }
    }

    pub fn connection(&self) -> Option<GatewayConnection> {
        self.connection.lock().ok().and_then(|g| g.clone())
    }

    pub fn start_and_wait<F>(
        self: &Arc<Self>,
        mut on_stage: F,
        on_watchdog_exhausted: Option<WatchdogExhaustedCallback>,
    ) -> Result<GatewayConnection, String>
    where
        F: FnMut(&str),
    {
        self.paths.ensure_ready()?;
        self.shutting_down.store(false, Ordering::SeqCst);

        on_stage("starting_gateway");
        let port = find_available_port(DEFAULT_PORT, MAX_PORT_CANDIDATES).ok_or_else(|| {
            format!(
                "端口 {DEFAULT_PORT} 及其后连续 {MAX_PORT_CANDIDATES} 个本地端口均被占用，无法启动 Prophex 网关。"
            )
        })?;

        self.spawn_child(port)?;
        on_stage("checking_storage");

        let base_url = format!("http://127.0.0.1:{port}");
        let http = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(2))
            .no_proxy()
            .build()
            .map_err(|e| format!("初始化本机探针客户端失败：{e}"))?;

        let deadline = Instant::now() + Duration::from_secs(45);
        let mut health_ok = false;
        while Instant::now() < deadline {
            if let Some(exit_msg) = self.check_premature_exit() {
                return Err(exit_msg);
            }
            if let Ok(resp) = http.get(format!("{base_url}/health")).send() {
                if resp.status().is_success() {
                    health_ok = true;
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(180));
        }

        if !health_ok {
            self.kill_child_now();
            return Err(format!(
                "本地网关在 45 秒内未就绪。请查看日志：{}",
                self.paths.data_dir.join("gateway-stdout.log").display()
            ));
        }

        on_stage("loading_workspace");
        let ui_deadline = Instant::now() + Duration::from_secs(6);
        let mut ui_ready = false;
        while Instant::now() < ui_deadline {
            if let Ok(resp) = http.get(format!("{base_url}/")).send() {
                if resp.status().is_success() {
                    if let Ok(body) = resp.text() {
                        if body.contains("data-prophex-runtime-config") {
                            ui_ready = true;
                            break;
                        }
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(120));
        }

        if !ui_ready {
            self.kill_child_now();
            return Err("本地网关已启动，但前端页面未能正常返回。请检查 app/web 资源完整性。".to_string());
        }

        let token = match read_token_file(&self.paths.data_dir) {
            Ok(token) => token,
            Err(err) => {
                self.kill_child_now();
                return Err(err);
            }
        };
        let conn = GatewayConnection {
            port,
            base_url,
            token,
        };
        if let Ok(mut guard) = self.connection.lock() {
            *guard = Some(conn.clone());
        }
        if let Ok(mut guard) = self.on_watchdog_exhausted.lock() {
            *guard = on_watchdog_exhausted;
        }

        self.ensure_watchdog_thread(port);
        Ok(conn)
    }

    fn spawn_child(&self, port: u16) -> Result<(), String> {
        self.kill_child_now();
        let log_path = self.paths.data_dir.join("gateway-stdout.log");
        rotate_log_if_needed(&log_path);
        let stdout_file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_path)
            .map_err(|e| format!("无法打开网关日志文件（{}）：{e}", log_path.display()))?;
        let stderr_file = stdout_file
            .try_clone()
            .map_err(|e| format!("无法复制日志句柄：{e}"))?;

        let mut cmd = Command::new(&self.paths.python_exe);
        cmd.args([
            "-m",
            "prophex_gateway.serve",
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
        ])
        .current_dir(&self.paths.app_root)
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout_file))
        .stderr(Stdio::from(stderr_file))
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME")
        .env_remove("PYTHONSTARTUP")
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONNOUSERSITE", "1")
        .env("PROPHEX_STATE_DIR", &self.paths.data_dir)
        .env("PROPHEX_HOST", "127.0.0.1")
        .env("PROPHEX_PORT", port.to_string())
        .env("PROPHEX_SERVE_WEB", "1")
        .env("PROPHEX_WEB_DIST", &self.paths.web_dist)
        .env("PROPHEX_DESKTOP_HOST", "1")
        .env("PROPHEX_WEB_ALLOWED_ORIGINS", "");

        if let Some(src) = &self.paths.gateway_src {
            cmd.env("PYTHONPATH", src);
        }

        #[cfg(target_os = "windows")]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let child = cmd.spawn().map_err(|e| {
            format!(
                "无法拉起内嵌 Python 网关（{}）：{e}",
                self.paths.python_exe.display()
            )
        })?;

        let mut guard = self
            .inner
            .lock()
            .map_err(|_| "网关进程状态锁异常。".to_string())?;

        #[cfg(target_os = "windows")]
        {
            if guard.job.is_none() {
                guard.job = JobObject::create();
            }
            if let Some(job) = &guard.job {
                job.assign(&child);
            }
        }

        guard.child = Some(child);
        Ok(())
    }

    fn check_premature_exit(&self) -> Option<String> {
        let mut guard = self.inner.lock().ok()?;
        let child = guard.child.as_mut()?;
        match child.try_wait() {
            Ok(Some(status)) => {
                let tail = read_log_tail(&self.paths.data_dir.join("gateway-stdout.log"), 6);
                guard.child = None;
                if tail.is_empty() {
                    Some(format!("本地网关异常退出（退出码：{status}）。"))
                } else {
                    Some(format!("本地网关异常退出（{status}）：\n{tail}"))
                }
            }
            _ => None,
        }
    }

    fn ensure_watchdog_thread(self: &Arc<Self>, port: u16) {
        if self.watchdog_started.swap(true, Ordering::SeqCst) {
            return;
        }
        let manager = Arc::clone(self);
        std::thread::spawn(move || {
            let mut restarts: u8 = 0;
            let mut started_at = Instant::now();
            loop {
                std::thread::sleep(Duration::from_millis(500));
                if manager.shutting_down.load(Ordering::SeqCst) {
                    break;
                }
                let exited = {
                    let mut guard = match manager.inner.lock() {
                        Ok(g) => g,
                        Err(_) => break,
                    };
                    match guard.child.as_mut() {
                        Some(child) => match child.try_wait() {
                            Ok(Some(status)) => {
                                guard.child = None;
                                Some(status.code().unwrap_or(1))
                            }
                            _ => None,
                        },
                        None => None,
                    }
                };
                let Some(code) = exited else {
                    continue;
                };
                if manager.shutting_down.load(Ordering::SeqCst) || code == 0 {
                    break;
                }
                if started_at.elapsed() >= Duration::from_secs(STABLE_UPTIME_SECS) {
                    restarts = 0;
                }
                if restarts >= MAX_RESTARTS {
                    let tail = read_log_tail(&manager.paths.data_dir.join("gateway-stdout.log"), 6);
                    let detail = if tail.is_empty() {
                        format!(
                            "本地网关在连续重启 {MAX_RESTARTS} 次后再次异常退出（退出码：{code}）。"
                        )
                    } else {
                        format!(
                            "本地网关在连续重启 {MAX_RESTARTS} 次后再次异常退出（退出码：{code}）：\n{tail}"
                        )
                    };
                    if let Ok(mut conn_guard) = manager.connection.lock() {
                        *conn_guard = None;
                    }
                    let callback = manager
                        .on_watchdog_exhausted
                        .lock()
                        .ok()
                        .and_then(|g| g.clone());
                    if let Some(cb) = callback {
                        cb(detail);
                    }
                    break;
                }
                let delay = RESTART_BACKOFF_SECS[usize::from(restarts).min(RESTART_BACKOFF_SECS.len() - 1)];
                std::thread::sleep(Duration::from_secs(delay));
                if manager.shutting_down.load(Ordering::SeqCst) {
                    break;
                }
                if manager.spawn_child(port).is_ok() {
                    started_at = Instant::now();
                    restarts += 1;
                }
            }
            manager.watchdog_started.store(false, Ordering::SeqCst);
        });
    }

    pub fn shutdown_gracefully(&self) {
        self.shutting_down.store(true, Ordering::SeqCst);
        if let Some(conn) = self.connection() {
            if let Ok(http) = reqwest::blocking::Client::builder()
                .timeout(Duration::from_secs(2))
                .no_proxy()
                .build()
            {
                let _ = http
                    .post(format!("{}/api/v1/system/shutdown", conn.base_url))
                    .header("X-Prophex-Token", &conn.token)
                    .send();
            }
        }

        let deadline = Instant::now() + Duration::from_secs(6);
        while Instant::now() < deadline {
            let still_running = {
                let mut guard = match self.inner.lock() {
                    Ok(g) => g,
                    Err(_) => break,
                };
                match guard.child.as_mut() {
                    Some(child) => match child.try_wait() {
                        Ok(Some(_)) => {
                            guard.child = None;
                            false
                        }
                        Ok(None) => true,
                        Err(_) => false,
                    },
                    None => false,
                }
            };
            if !still_running {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }

        self.kill_child_now();
    }

    fn kill_child_now(&self) {
        if let Ok(mut guard) = self.inner.lock() {
            if let Some(child) = guard.child.as_mut() {
                let _ = child.kill();
                let _ = child.wait();
            }
            guard.child = None;
        }
    }
}

fn find_available_port(base_port: u16, max_candidates: u16) -> Option<u16> {
    for offset in 0..max_candidates {
        let port = base_port.saturating_add(offset);
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Some(port);
        }
    }
    None
}

fn read_token_file(data_dir: &Path) -> Result<String, String> {
    let token_path = data_dir.join(".token");
    let raw = fs::read_to_string(&token_path).map_err(|e| {
        format!(
            "未能读取本机访问令牌（{}）：{e}",
            token_path.display()
        )
    })?;
    let trimmed = raw.trim().to_string();
    if trimmed.len() < 12 {
        return Err("本机访问令牌格式无效。".to_string());
    }
    Ok(trimmed)
}

fn rotate_log_if_needed(log_path: &Path) {
    let Ok(meta) = fs::metadata(log_path) else {
        return;
    };
    if meta.len() < LOG_MAX_BYTES {
        return;
    }
    let backup2 = log_path.with_extension("log.2");
    let backup1 = log_path.with_extension("log.1");
    let _ = fs::remove_file(&backup2);
    if backup1.exists() {
        let _ = fs::rename(&backup1, &backup2);
    }
    let _ = fs::rename(log_path, &backup1);
}

fn read_log_tail(log_path: &Path, max_lines: usize) -> String {
    let Ok(mut file) = fs::File::open(log_path) else {
        return String::new();
    };
    let Ok(meta) = file.metadata() else {
        return String::new();
    };
    let start_offset = meta.len().saturating_sub(LOG_TAIL_MAX_BYTES);
    if start_offset > 0 && file.seek(SeekFrom::Start(start_offset)).is_err() {
        return String::new();
    }
    let mut raw = Vec::new();
    if file.read_to_end(&mut raw).is_err() {
        return String::new();
    }
    let buf = String::from_utf8_lossy(&raw);
    let mut lines: Vec<&str> = buf
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .collect();
    if start_offset > 0 && !lines.is_empty() {
        lines.remove(0);
    }
    let start = lines.len().saturating_sub(max_lines);
    lines[start..].join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn unique_temp_dir(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "prophex-gw-test-{tag}-{}-{nanos}",
            std::process::id()
        ));
        fs::create_dir_all(&dir).expect("create temp test dir");
        dir
    }

    #[test]
    fn read_log_tail_handles_large_file_with_bounded_tail_seek() {
        let dir = unique_temp_dir("tail");
        let log_path = dir.join("gateway-stdout.log");
        let mut content = "x".repeat(80 * 1024);
        content.push_str("\nline-a\nline-b\n中文日志末尾\n");
        fs::write(&log_path, content.as_bytes()).expect("write large log");

        let tail = read_log_tail(&log_path, 2);
        assert_eq!(tail, "line-b\n中文日志末尾");
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn read_token_file_validates_minimum_length() {
        let dir = unique_temp_dir("token");
        fs::write(dir.join(".token"), "short").expect("write short token");
        assert!(read_token_file(&dir).is_err());

        fs::write(dir.join(".token"), "  valid-token-123456  \n").expect("write valid token");
        assert_eq!(
            read_token_file(&dir).expect("read valid token"),
            "valid-token-123456"
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn rotate_log_if_needed_skips_small_and_rotates_oversized_file() {
        let dir = unique_temp_dir("rotate");
        let log_path = dir.join("gateway-stdout.log");
        fs::write(&log_path, b"small").expect("write small log");
        rotate_log_if_needed(&log_path);
        assert!(log_path.is_file());
        assert!(!log_path.with_extension("log.1").exists());

        let file = fs::File::create(&log_path).expect("create oversized log");
        file.set_len(LOG_MAX_BYTES).expect("set oversized length");
        drop(file);
        rotate_log_if_needed(&log_path);
        assert!(!log_path.exists());
        assert!(log_path.with_extension("log.1").is_file());
        let _ = fs::remove_dir_all(&dir);
    }
}
