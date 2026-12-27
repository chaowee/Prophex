use crate::desktop_error::ErrorPayload;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BootStage {
    StartingGateway,
    CheckingStorage,
    LoadingWorkspace,
    Ready,
    Error,
}

impl BootStage {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::StartingGateway => "starting_gateway",
            Self::CheckingStorage => "checking_storage",
            Self::LoadingWorkspace => "loading_workspace",
            Self::Ready => "ready",
            Self::Error => "error",
        }
    }

    pub fn is_terminal(self) -> bool {
        matches!(self, Self::Ready | Self::Error)
    }
}

#[derive(Debug, Clone)]
pub struct BootMachine {
    stage: BootStage,
    error: Option<ErrorPayload>,
}

impl BootMachine {
    pub fn new(initial_error: Option<ErrorPayload>) -> Self {
        match initial_error {
            Some(error) => Self {
                stage: BootStage::Error,
                error: Some(error),
            },
            None => Self {
                stage: BootStage::StartingGateway,
                error: None,
            },
        }
    }

    pub fn transition(&mut self, stage: BootStage, error: Option<ErrorPayload>) {
        self.stage = stage;
        self.error = error;
    }

    pub fn stage(&self) -> BootStage {
        self.stage
    }

    pub fn error(&self) -> Option<ErrorPayload> {
        self.error.clone()
    }

    pub fn should_replay(&self, target: BootStage, in_workspace: bool, exiting: bool) -> bool {
        !in_workspace && !exiting && self.stage == target && target.is_terminal()
    }

    pub fn can_handoff(&self, has_connection: bool, in_workspace: bool, exiting: bool) -> bool {
        has_connection && !in_workspace && !exiting && self.stage == BootStage::Ready
    }
}

#[cfg(test)]
mod tests {
    use super::{BootMachine, BootStage};
    use crate::desktop_error::ErrorPayload;

    #[test]
    fn boot_stages_progress_to_ready_and_replay_only_the_matching_terminal_stage() {
        let mut machine = BootMachine::new(None);
        assert_eq!(machine.stage(), BootStage::StartingGateway);
        assert!(!machine.stage().is_terminal());
        assert!(!machine.should_replay(BootStage::Ready, false, false));

        machine.transition(BootStage::CheckingStorage, None);
        machine.transition(BootStage::LoadingWorkspace, None);
        assert!(!machine.should_replay(BootStage::Ready, false, false));

        machine.transition(BootStage::Ready, None);
        assert!(machine.should_replay(BootStage::Ready, false, false));
        assert!(!machine.should_replay(BootStage::Error, false, false));
        assert!(!machine.should_replay(BootStage::Ready, true, false));
        assert!(!machine.should_replay(BootStage::Ready, false, true));
    }

    #[test]
    fn initial_error_is_a_terminal_error_state_with_structured_payload() {
        let error = ErrorPayload::new("error.python_missing").with_text("path", "runtime");
        let machine = BootMachine::new(Some(error.clone()));
        assert_eq!(machine.stage(), BootStage::Error);
        assert_eq!(machine.error(), Some(error));
        assert!(machine.should_replay(BootStage::Error, false, false));
        assert!(!machine.can_handoff(true, false, false));
    }

    #[test]
    fn handoff_requires_ready_state_and_a_live_connection() {
        let mut machine = BootMachine::new(None);
        assert!(!machine.can_handoff(true, false, false));
        machine.transition(BootStage::Ready, None);
        assert!(machine.can_handoff(true, false, false));
        assert!(!machine.can_handoff(false, false, false));
        assert!(!machine.can_handoff(true, true, false));
        assert!(!machine.can_handoff(true, false, true));
    }
}
