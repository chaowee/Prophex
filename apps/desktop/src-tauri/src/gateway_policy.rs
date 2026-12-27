use crate::desktop_error::ErrorPayload;

pub const MAX_RESTARTS: u8 = 3;
pub const RESTART_BACKOFF_SECS: [u64; 3] = [2, 4, 8];
pub const STABLE_UPTIME_SECS: u64 = 60;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum WatchdogAction {
    Monitor,
    RespawnAfter { delay_secs: u64 },
    Exhausted { reason: ErrorPayload },
}

#[derive(Debug, Default)]
pub struct WatchdogPolicy {
    restarts: u8,
    last_reason: Option<ErrorPayload>,
}

impl WatchdogPolicy {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn on_child_exit(&mut self, exit_code: i32, uptime_secs: u64) -> WatchdogAction {
        if uptime_secs >= STABLE_UPTIME_SECS {
            self.restarts = 0;
        }
        self.last_reason = Some(
            ErrorPayload::new("error.exit_code").with_text("exit_code", exit_code.to_string()),
        );
        self.after_failure()
    }

    pub fn on_restart_failed(&mut self, reason: ErrorPayload) -> WatchdogAction {
        self.restarts = self.restarts.saturating_add(1);
        self.last_reason = Some(reason);
        self.after_failure()
    }

    pub fn on_restart_healthy(&mut self) -> WatchdogAction {
        self.restarts = self.restarts.saturating_add(1);
        WatchdogAction::Monitor
    }

    fn after_failure(&mut self) -> WatchdogAction {
        if self.restarts >= MAX_RESTARTS {
            let reason = self.last_reason.clone().unwrap_or_else(|| {
                ErrorPayload::new("error.exit_code").with_text("exit_code", "1")
            });
            return WatchdogAction::Exhausted { reason };
        }
        let index = usize::from(self.restarts).min(RESTART_BACKOFF_SECS.len() - 1);
        WatchdogAction::RespawnAfter {
            delay_secs: RESTART_BACKOFF_SECS[index],
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{WatchdogAction, WatchdogPolicy, STABLE_UPTIME_SECS};
    use crate::desktop_error::ErrorPayload;

    fn exit_reason(code: i32) -> ErrorPayload {
        ErrorPayload::new("error.exit_code").with_text("exit_code", code.to_string())
    }

    #[test]
    fn three_quick_exits_exhaust_the_restart_budget_with_documented_backoff() {
        let mut policy = WatchdogPolicy::new();

        assert_eq!(
            policy.on_child_exit(1, 0),
            WatchdogAction::RespawnAfter { delay_secs: 2 }
        );
        assert_eq!(policy.on_restart_healthy(), WatchdogAction::Monitor);
        assert_eq!(
            policy.on_child_exit(1, 0),
            WatchdogAction::RespawnAfter { delay_secs: 4 }
        );
        assert_eq!(policy.on_restart_healthy(), WatchdogAction::Monitor);
        assert_eq!(
            policy.on_child_exit(1, 0),
            WatchdogAction::RespawnAfter { delay_secs: 8 }
        );
        assert_eq!(policy.on_restart_healthy(), WatchdogAction::Monitor);
        assert_eq!(
            policy.on_child_exit(7, 0),
            WatchdogAction::Exhausted {
                reason: exit_reason(7)
            }
        );
    }

    #[test]
    fn stable_uptime_resets_the_restart_counter() {
        let mut policy = WatchdogPolicy::new();
        for delay in super::RESTART_BACKOFF_SECS {
            assert_eq!(
                policy.on_child_exit(1, 0),
                WatchdogAction::RespawnAfter { delay_secs: delay }
            );
            assert_eq!(policy.on_restart_healthy(), WatchdogAction::Monitor);
        }
        assert_eq!(policy.restarts, 3);
        assert_eq!(
            policy.on_child_exit(0, STABLE_UPTIME_SECS),
            WatchdogAction::RespawnAfter { delay_secs: 2 }
        );
        assert_eq!(policy.restarts, 0);
    }

    #[test]
    fn spawn_or_health_failure_counts_toward_the_same_budget() {
        let mut policy = WatchdogPolicy::new();
        let spawn_failed = ErrorPayload::new("error.gateway_spawn").with_text("path", "python");
        let health_timeout = ErrorPayload::new("error.gateway_ready_timeout")
            .with_text("seconds", "45")
            .with_text("log_path", "gateway-stdout.log");
        let third = ErrorPayload::new("error.gateway_state_lock");
        assert_eq!(
            policy.on_child_exit(1, 0),
            WatchdogAction::RespawnAfter { delay_secs: 2 }
        );
        assert_eq!(
            policy.on_restart_failed(spawn_failed),
            WatchdogAction::RespawnAfter { delay_secs: 4 }
        );
        assert_eq!(
            policy.on_restart_failed(health_timeout),
            WatchdogAction::RespawnAfter { delay_secs: 8 }
        );
        assert_eq!(
            policy.on_restart_failed(third.clone()),
            WatchdogAction::Exhausted { reason: third }
        );
    }
}
