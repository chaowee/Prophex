use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::boot_state::BootStage;
use crate::desktop_error::ErrorPayload;
use crate::gateway_io::{
    find_available_port, read_log_tail, read_token_file, rotate_log_if_needed,
};
#[cfg(target_os = "windows")]
use crate::gateway_job::JobObject;
use crate::gateway_policy::{WatchdogAction, WatchdogPolicy, MAX_RESTARTS};
use crate::paths::DesktopPaths;

const DEFAULT_PORT: u16 = 18432;
const MAX_PORT_CANDIDATES: u16 = 10;
const READY_MARKER: &str = "PROPHEX_GATEWAY_READY";
const READY_TIMEOUT_SECS: u64 = 45;

fn resolve_base_port() -> u16 {
    std::env::var("PROPHEX_PORT")
        .ok()
        .and_then(|raw| raw.trim().parse::<u16>().ok())
        .filter(|&port| port > 0)
        .unwrap_or(DEFAULT_PORT)
}

fn resolve_max_port_candidates() -> u16 {
    std::env::var("PROPHEX_MAX_GATEWAY_PORT_CANDIDATES")
        .ok()
        .and_then(|raw| raw.trim().parse::<u16>().ok())
        .map(|count| count.clamp(1, 64))
        .unwrap_or(MAX_PORT_CANDIDATES)
}

pub type WatchdogExhaustedCallback = Arc<dyn Fn(ErrorPayload) + Send + Sync>;

#[derive(Clone, Debug)]
pub struct GatewayConnection {
    pub port: u16,
    pub base_url: String,
    pub token: String,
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
    ) -> Result<GatewayConnection, ErrorPayload>
    where
        F: FnMut(BootStage),
    {
        if self.shutting_down.load(Ordering::SeqCst) {
            return Err(ErrorPayload::new("error.app_exiting"));
        }
        let paths = self.current_paths();
        paths.ensure_ready()?;

        on_stage(BootStage::StartingGateway);
        let base_port = resolve_base_port();
        let max_candidates = resolve_max_port_candidates();
        let port = find_available_port(base_port, max_candidates).ok_or_else(|| {
            ErrorPayload::new("error.port_unavailable")
                .with_text("base_port", base_port.to_string())
                .with_text("candidate_count", max_candidates.to_string())
        })?;

        let ready_rx = self.spawn_child(port)?;
        on_stage(BootStage::CheckingStorage);
        if let Err(error) = self.wait_until_healthy(port, ready_rx) {
            self.kill_child_now();
            return Err(error);
        }

        on_stage(BootStage::LoadingWorkspace);
        if let Err(error) = self.wait_until_ui_ready(port) {
            self.kill_child_now();
            return Err(error);
        }

        let base_url = format!("http://127.0.0.1:{port}");
        let token = match read_token_file(&paths.data_dir) {
            Ok(token) => token,
            Err(error) => {
                self.kill_child_now();
                return Err(error);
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

    fn probe_client() -> Result<reqwest::blocking::Client, ErrorPayload> {
        reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(2))
            .no_proxy()
            .build()
            .map_err(|error| {
                ErrorPayload::new("error.probe_client_init").with_text("error", error.to_string())
            })
    }

    fn wait_until_healthy(&self, port: u16, ready_rx: Receiver<()>) -> Result<(), ErrorPayload> {
        let base_url = format!("http://127.0.0.1:{port}");
        let http = Self::probe_client()?;
        let deadline = Instant::now() + Duration::from_secs(READY_TIMEOUT_SECS);
        let ready_deadline = Instant::now() + Duration::from_secs(12);
        while Instant::now() < ready_deadline && Instant::now() < deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                return Err(ErrorPayload::new("error.app_exiting"));
            }
            if let Some(error) = self.check_premature_exit() {
                return Err(error);
            }
            match ready_rx.recv_timeout(Duration::from_millis(100)) {
                Ok(()) | Err(RecvTimeoutError::Disconnected) => break,
                Err(RecvTimeoutError::Timeout) => {}
            }
        }

        while Instant::now() < deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                return Err(ErrorPayload::new("error.app_exiting"));
            }
            if let Some(error) = self.check_premature_exit() {
                return Err(error);
            }
            if let Ok(resp) = http.get(format!("{base_url}/health")).send() {
                if resp.status().is_success() {
                    return Ok(());
                }
            }
            std::thread::sleep(Duration::from_millis(120));
        }
        Err(ErrorPayload::new("error.gateway_ready_timeout")
            .with_text("seconds", READY_TIMEOUT_SECS.to_string())
            .with_text(
                "log_path",
                self.current_paths()
                    .data_dir
                    .join("gateway-stdout.log")
                    .display()
                    .to_string(),
            ))
    }

    fn wait_until_ui_ready(&self, port: u16) -> Result<(), ErrorPayload> {
        let base_url = format!("http://127.0.0.1:{port}");
        let http = Self::probe_client()?;
        let ui_deadline = Instant::now() + Duration::from_secs(6);
        while Instant::now() < ui_deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                return Err(ErrorPayload::new("error.app_exiting"));
            }
            if let Some(error) = self.check_premature_exit() {
                return Err(error);
            }
            if let Ok(resp) = http.get(format!("{base_url}/")).send() {
                if resp.status().is_success() {
                    if let Ok(body) = resp.text() {
                        if body.contains("data-prophex-runtime-config") {
                            return Ok(());
                        }
                    }
                }
            }
            std::thread::sleep(Duration::from_millis(120));
        }
        Err(ErrorPayload::new("error.frontend_not_ready"))
    }

    fn take_exit_rx(&self) -> Option<Receiver<()>> {
        self.inner.lock().ok().and_then(|mut g| g.exit_rx.take())
    }

    fn spawn_child(&self, port: u16) -> Result<Receiver<()>, ErrorPayload> {
        if self.shutting_down.load(Ordering::SeqCst) {
            return Err(ErrorPayload::new("error.app_exiting"));
        }
        self.kill_child_now();
        let paths = self.current_paths();
        let log_path = paths.data_dir.join("gateway-stdout.log");
        rotate_log_if_needed(&log_path);
        let stdout_file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&log_path)
            .map_err(|error| {
                ErrorPayload::new("error.gateway_log_open")
                    .with_text("path", log_path.display().to_string())
                    .with_text("error", error.to_string())
            })?;
        let stderr_file = stdout_file.try_clone().map_err(|error| {
            ErrorPayload::new("error.gateway_log_clone").with_text("error", error.to_string())
        })?;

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

        let mut child = cmd.spawn().map_err(|error| {
            ErrorPayload::new("error.gateway_spawn")
                .with_text("path", paths.python_exe.display().to_string())
                .with_text("error", error.to_string())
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
            .map_err(|_| ErrorPayload::new("error.gateway_state_lock"))?;

        if self.shutting_down.load(Ordering::SeqCst) {
            let _ = child.kill();
            let _ = child.wait();
            return Err(ErrorPayload::new("error.app_exiting"));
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

    fn check_premature_exit(&self) -> Option<ErrorPayload> {
        let mut guard = self.inner.lock().ok()?;
        let child = guard.child.as_mut()?;
        match child.try_wait() {
            Ok(Some(status)) => {
                let tail =
                    read_log_tail(&self.current_paths().data_dir.join("gateway-stdout.log"), 6);
                guard.child = None;
                let status_text = status.to_string();
                if tail.is_empty() {
                    Some(
                        ErrorPayload::new("error.gateway_premature_exit")
                            .with_text("status", status_text),
                    )
                } else {
                    Some(
                        ErrorPayload::new("error.gateway_premature_exit_log")
                            .with_text("status", status_text)
                            .with_text("tail", tail),
                    )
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
            let exhausted_reason = manager.run_watchdog(port);
            manager.watchdog_started.store(false, Ordering::SeqCst);
            if let Some(reason) = exhausted_reason {
                manager.notify_watchdog_exhausted(reason);
            }
        });
    }

    fn run_watchdog(&self, port: u16) -> Option<ErrorPayload> {
        let mut policy = WatchdogPolicy::new();
        let mut started_at = Instant::now();
        let mut exit_rx = self.take_exit_rx();
        loop {
            if self.shutting_down.load(Ordering::SeqCst) {
                return None;
            }
            let mut signalled = false;
            match exit_rx.as_ref() {
                Some(rx) => {
                    signalled = rx.recv_timeout(Duration::from_secs(5)).is_ok();
                }
                None => std::thread::sleep(Duration::from_millis(500)),
            }
            if self.shutting_down.load(Ordering::SeqCst) {
                return None;
            }

            let attempts = if signalled { 12 } else { 1 };
            let mut exited = None;
            for attempt in 0..attempts {
                if self.shutting_down.load(Ordering::SeqCst) {
                    return None;
                }
                exited = {
                    let mut guard = match self.inner.lock() {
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
            let Some(code) = exited else {
                continue;
            };

            let mut action = policy.on_child_exit(code, started_at.elapsed().as_secs());
            loop {
                match action {
                    WatchdogAction::Monitor => break,
                    WatchdogAction::Exhausted { reason } => return Some(reason),
                    WatchdogAction::RespawnAfter { delay_secs } => {
                        if !self.wait_before_respawn(delay_secs) {
                            return None;
                        }
                        let next_action = match self.spawn_child(port) {
                            Ok(ready_rx) => match self.wait_until_healthy(port, ready_rx) {
                                Ok(()) => match self.refresh_connection_after_restart(port) {
                                    Ok(()) => {
                                        exit_rx = self.take_exit_rx();
                                        started_at = Instant::now();
                                        policy.on_restart_healthy()
                                    }
                                    Err(err) => {
                                        self.kill_child_now();
                                        if self.shutting_down.load(Ordering::SeqCst) {
                                            return None;
                                        }
                                        policy.on_restart_failed(err)
                                    }
                                },
                                Err(err) => {
                                    self.kill_child_now();
                                    if self.shutting_down.load(Ordering::SeqCst) {
                                        return None;
                                    }
                                    policy.on_restart_failed(err)
                                }
                            },
                            Err(err) => {
                                if self.shutting_down.load(Ordering::SeqCst) {
                                    return None;
                                }
                                policy.on_restart_failed(err)
                            }
                        };
                        action = next_action;
                    }
                }
            }
        }
    }

    fn refresh_connection_after_restart(&self, port: u16) -> Result<(), ErrorPayload> {
        let token = read_token_file(&self.current_paths().data_dir)?;
        let conn = GatewayConnection {
            port,
            base_url: format!("http://127.0.0.1:{port}"),
            token,
        };
        if let Ok(mut guard) = self.connection.lock() {
            *guard = Some(conn);
            Ok(())
        } else {
            Err(ErrorPayload::new("error.gateway_state_lock"))
        }
    }

    fn wait_before_respawn(&self, delay_secs: u64) -> bool {
        let deadline = Instant::now() + Duration::from_secs(delay_secs);
        while Instant::now() < deadline {
            if self.shutting_down.load(Ordering::SeqCst) {
                return false;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
        !self.shutting_down.load(Ordering::SeqCst)
    }

    fn notify_watchdog_exhausted(&self, reason: ErrorPayload) {
        let log_path = self.current_paths().data_dir.join("gateway-stdout.log");
        let tail = read_log_tail(&log_path, 6);
        let detail = if tail.is_empty() {
            ErrorPayload::new("error.watchdog_exhausted")
                .with_text("max_restarts", MAX_RESTARTS.to_string())
                .with_error("reason", reason)
        } else {
            ErrorPayload::new("error.watchdog_exhausted_log")
                .with_text("max_restarts", MAX_RESTARTS.to_string())
                .with_error("reason", reason)
                .with_text("tail", tail)
        };
        if let Ok(mut conn_guard) = self.connection.lock() {
            *conn_guard = None;
        }
        let callback = self
            .on_watchdog_exhausted
            .lock()
            .ok()
            .and_then(|g| g.clone());
        if let Some(cb) = callback {
            cb(detail);
        }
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
