use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::gateway_io::{
    find_available_port, read_log_tail, read_token_file, rotate_log_if_needed,
};
use crate::paths::DesktopPaths;

const DEFAULT_PORT: u16 = 18432;
const MAX_PORT_CANDIDATES: u16 = 10;
const MAX_RESTARTS: u8 = 3;
const RESTART_BACKOFF_SECS: [u64; 3] = [2, 4, 8];
const STABLE_UPTIME_SECS: u64 = 60;
const READY_MARKER: &str = "PROPHEX_GATEWAY_READY";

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
    exit_rx: Option<Receiver<()>>,
    exit_tx: Option<Sender<()>>,
    #[cfg(target_os = "windows")]
    job: Option<JobObject>,
}

pub struct GatewayManager {
    paths: Mutex<DesktopPaths>,
    inner: Mutex<ManagedChild>,
    connection: Mutex<Option<GatewayConnection>>,
    on_watchdog_exhausted: Mutex<Option<WatchdogExhaustedCallback>>,
    shutdown_lock: Mutex<()>,
    shutting_down: AtomicBool,
    watchdog_started: AtomicBool,
}

impl GatewayManager {
    pub fn new(paths: DesktopPaths) -> Self {
        Self {
            paths: Mutex::new(paths),
            inner: Mutex::new(ManagedChild {
                child: None,
                exit_rx: None,
                exit_tx: None,
                #[cfg(target_os = "windows")]
                job: None,
            }),
            connection: Mutex::new(None),
            on_watchdog_exhausted: Mutex::new(None),
            shutdown_lock: Mutex::new(()),
            shutting_down: AtomicBool::new(false),
            watchdog_started: AtomicBool::new(false),
        }
    }

    pub fn update_paths(&self, paths: DesktopPaths) {
        if let Ok(mut guard) = self.paths.lock() {
            *guard = paths;
        }
    }

    fn current_paths(&self) -> DesktopPaths {
        self.paths
            .lock()
            .map(|g| g.clone())
            .expect("gateway paths mutex poisoned")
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
        if self.shutting_down.load(Ordering::SeqCst) {
            return Err("应用正在退出。".to_string());
        }
        let paths = self.current_paths();
        paths.ensure_ready()?;

        on_stage("starting_gateway");
        let port = find_available_port(DEFAULT_PORT, MAX_PORT_CANDIDATES).ok_or_else(|| {
            format!(
                "端口 {DEFAULT_PORT} 及其后连续 {MAX_PORT_CANDIDATES} 个本地端口均被占用，无法启动 Prophex 网关。"
            )
        })?;

        let ready_rx = self.spawn_child(port)?;
        on_stage("checking_storage");

        let base_url = format!("http://127.0.0.1:{port}");
        let http = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(2))
            .no_proxy()
            .build()
            .map_err(|e| format!("初始化本机探针客户端失败：{e}"))?;

        // 优先等待 stdout 就绪标记避开 Windows 回环 SYN 重试停顿，同时给标记等待设上限以兜底进入 /health 探针。
        let deadline = Instant::now() + Duration::from_secs(45);
        let ready_deadline = Instant::now() + Duration::from_secs(12);
        while Instant::now() < ready_deadline && Instant::now() < deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                self.kill_child_now();
                return Err("应用正在退出。".to_string());
            }
            if let Some(exit_msg) = self.check_premature_exit() {
                return Err(exit_msg);
            }
            match ready_rx.recv_timeout(Duration::from_millis(100)) {
                Ok(()) | Err(RecvTimeoutError::Disconnected) => break,
                Err(RecvTimeoutError::Timeout) => {}
            }
        }

        let mut health_ok = false;
        while Instant::now() < deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                self.kill_child_now();
                return Err("应用正在退出。".to_string());
            }
            if let Some(exit_msg) = self.check_premature_exit() {
                return Err(exit_msg);
            }
            if let Ok(resp) = http.get(format!("{base_url}/health")).send() {
                if resp.status().is_success() {
                    health_ok = true;
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(120));
        }

        if !health_ok {
            self.kill_child_now();
            return Err(format!(
                "本地网关在 45 秒内未就绪。请查看日志：{}",
                paths.data_dir.join("gateway-stdout.log").display()
            ));
        }

        on_stage("loading_workspace");
        let ui_deadline = Instant::now() + Duration::from_secs(6);
        let mut ui_ready = false;
        while Instant::now() < ui_deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                self.kill_child_now();
                return Err("应用正在退出。".to_string());
            }
            if let Some(exit_msg) = self.check_premature_exit() {
                return Err(exit_msg);
            }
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

        let token = match read_token_file(&paths.data_dir) {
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

    fn take_exit_rx(&self) -> Option<Receiver<()>> {
        self.inner.lock().ok().and_then(|mut g| g.exit_rx.take())
    }

    fn spawn_child(&self, port: u16) -> Result<Receiver<()>, String> {
        if self.shutting_down.load(Ordering::SeqCst) {
            return Err("应用正在退出。".to_string());
        }
        self.kill_child_now();
        let paths = self.current_paths();
        let log_path = paths.data_dir.join("gateway-stdout.log");
        rotate_log_if_needed(&log_path);
        let stdout_file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_path)
            .map_err(|e| format!("无法打开网关日志文件（{}）：{e}", log_path.display()))?;
        let stderr_file = stdout_file
            .try_clone()
            .map_err(|e| format!("无法复制日志句柄：{e}"))?;

        let mut cmd = Command::new(&paths.python_exe);
        cmd.args([
            "-m",
            "prophex_gateway.serve",
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
        ])
        .current_dir(&paths.app_root)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(stderr_file))
        .env_remove("PYTHONPATH")
        .env_remove("PYTHONHOME")
        .env_remove("PYTHONSTARTUP")
        .env_remove("PROPHEX_LOCAL_TOKEN")
        .env_remove("PROPHEX_ENV")
        .env("PYTHONUTF8", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONNOUSERSITE", "1")
        .env("PROPHEX_STATE_DIR", &paths.data_dir)
        .env("PROPHEX_HOST", "127.0.0.1")
        .env("PROPHEX_PORT", port.to_string())
        .env("PROPHEX_SERVE_WEB", "1")
        .env("PROPHEX_WEB_DIST", &paths.web_dist)
        .env("PROPHEX_DESKTOP_HOST", "1")
        .env("PROPHEX_WEB_ALLOWED_ORIGINS", "");

        if let Some(src) = &paths.gateway_src {
            cmd.env("PYTHONPATH", src);
        }

        #[cfg(target_os = "windows")]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }

        let mut child = cmd.spawn().map_err(|e| {
            format!(
                "无法拉起内嵌 Python 网关（{}）：{e}",
                paths.python_exe.display()
            )
        })?;

        let (ready_tx, ready_rx) = mpsc::channel::<()>();
        let (exit_tx, exit_rx) = mpsc::channel::<()>();
        let drainer_exit_tx = exit_tx.clone();
        if let Some(stdout) = child.stdout.take() {
            let mut log_writer = stdout_file;
            std::thread::spawn(move || {
                let mut reader = BufReader::new(stdout);
                let mut buf = Vec::new();
                let mut signaled = false;
                loop {
                    buf.clear();
                    match reader.read_until(b'\n', &mut buf) {
                        Ok(0) | Err(_) => break,
                        Ok(_) => {
                            let _ = log_writer.write_all(&buf);
                            let _ = log_writer.flush();
                            if !signaled && String::from_utf8_lossy(&buf).trim() == READY_MARKER {
                                signaled = true;
                                let _ = ready_tx.send(());
                            }
                        }
                    }
                }
                let _ = drainer_exit_tx.send(());
            });
        }

        let mut guard = self
            .inner
            .lock()
            .map_err(|_| "网关进程状态锁异常。".to_string())?;

        if self.shutting_down.load(Ordering::SeqCst) {
            let _ = child.kill();
            let _ = child.wait();
            return Err("应用正在退出。".to_string());
        }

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
        guard.exit_rx = Some(exit_rx);
        guard.exit_tx = Some(exit_tx);
        Ok(ready_rx)
    }

    fn check_premature_exit(&self) -> Option<String> {
        let mut guard = self.inner.lock().ok()?;
        let child = guard.child.as_mut()?;
        match child.try_wait() {
            Ok(Some(status)) => {
                let tail = read_log_tail(&self.current_paths().data_dir.join("gateway-stdout.log"), 6);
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
            let mut needs_respawn = false;
            let mut last_reason = String::new();
            let mut exit_rx = manager.take_exit_rx();
            loop {
                let mut signalled = false;
                if !needs_respawn {
                    match exit_rx.as_ref() {
                        Some(rx) => {
                            signalled = rx.recv_timeout(Duration::from_secs(5)).is_ok();
                        }
                        None => std::thread::sleep(Duration::from_millis(500)),
                    }
                }
                if manager.shutting_down.load(Ordering::SeqCst) {
                    break;
                }
                if !needs_respawn {
                    let attempts = if signalled { 12 } else { 1 };
                    let mut exited = None;
                    for attempt in 0..attempts {
                        if manager.shutting_down.load(Ordering::SeqCst) {
                            break;
                        }
                        exited = {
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
                        if exited.is_some() || attempt + 1 >= attempts {
                            break;
                        }
                        std::thread::sleep(Duration::from_millis(25));
                    }
                    if manager.shutting_down.load(Ordering::SeqCst) {
                        break;
                    }
                    let Some(code) = exited else {
                        continue;
                    };
                    if started_at.elapsed() >= Duration::from_secs(STABLE_UPTIME_SECS) {
                        restarts = 0;
                    }
                    last_reason = format!("退出码：{code}");
                    needs_respawn = true;
                }

                if restarts >= MAX_RESTARTS {
                    let log_path = manager.current_paths().data_dir.join("gateway-stdout.log");
                    let tail = read_log_tail(&log_path, 6);
                    let detail = if tail.is_empty() {
                        format!(
                            "本地网关在连续重启 {MAX_RESTARTS} 次后仍未恢复（{last_reason}）。"
                        )
                    } else {
                        format!(
                            "本地网关在连续重启 {MAX_RESTARTS} 次后仍未恢复（{last_reason}）：\n{tail}"
                        )
                    };
                    if let Ok(mut conn_guard) = manager.connection.lock() {
                        *conn_guard = None;
                    }
                    manager.watchdog_started.store(false, Ordering::SeqCst);
                    let callback = manager
                        .on_watchdog_exhausted
                        .lock()
                        .ok()
                        .and_then(|g| g.clone());
                    if let Some(cb) = callback {
                        cb(detail);
                    }
                    return;
                }
                let delay = RESTART_BACKOFF_SECS[usize::from(restarts).min(RESTART_BACKOFF_SECS.len() - 1)];
                let sleep_until = Instant::now() + Duration::from_secs(delay);
                while Instant::now() < sleep_until {
                    if manager.shutting_down.load(Ordering::SeqCst) {
                        break;
                    }
                    std::thread::sleep(Duration::from_millis(200));
                }
                if manager.shutting_down.load(Ordering::SeqCst) {
                    break;
                }
                match manager.spawn_child(port) {
                    Ok(_ready_rx) => {
                        exit_rx = manager.take_exit_rx();
                        started_at = Instant::now();
                        restarts += 1;
                        needs_respawn = false;
                    }
                    Err(err) => {
                        restarts += 1;
                        last_reason = err;
                    }
                }
            }
            manager.watchdog_started.store(false, Ordering::SeqCst);
        });
    }

    pub fn shutdown_gracefully(&self) {
        self.shutting_down.store(true, Ordering::SeqCst);
        let _shutdown_guard = self.shutdown_lock.lock();
        if let Ok(guard) = self.inner.lock() {
            if let Some(tx) = guard.exit_tx.as_ref() {
                let _ = tx.send(());
            }
        }
        let active_conn = self.connection.lock().ok().and_then(|mut g| g.take());
        let sent_shutdown = if let Some(conn) = active_conn {
            if let Ok(http) = reqwest::blocking::Client::builder()
                .timeout(Duration::from_secs(2))
                .no_proxy()
                .build()
            {
                http.post(format!("{}/api/v1/system/shutdown", conn.base_url))
                    .header("X-Prophex-Token", &conn.token)
                    .send()
                    .map(|resp| resp.status().is_success())
                    .unwrap_or(false)
            } else {
                false
            }
        } else {
            false
        };

        if !sent_shutdown {
            self.kill_child_now();
            return;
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
            guard.exit_rx = None;
            guard.exit_tx = None;
        }
    }
}
