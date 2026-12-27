use std::collections::BTreeMap;

use serde::Serialize;

/// 桌面壳对前端、过渡页与通知暴露的结构化错误：只带文案键与参数，不携带成句文本。
#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ErrorPayload {
    pub code: &'static str,
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub params: BTreeMap<String, ErrorParam>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(untagged)]
pub enum ErrorParam {
    Text(String),
    Error(Box<ErrorPayload>),
}

impl ErrorPayload {
    pub fn new(code: &'static str) -> Self {
        Self {
            code,
            params: BTreeMap::new(),
        }
    }

    pub fn with_text(mut self, name: &str, value: impl Into<String>) -> Self {
        self.params
            .insert(name.to_string(), ErrorParam::Text(value.into()));
        self
    }

    pub fn with_error(mut self, name: &str, value: ErrorPayload) -> Self {
        self.params
            .insert(name.to_string(), ErrorParam::Error(Box::new(value)));
        self
    }
}

#[cfg(test)]
mod tests {
    use super::{ErrorParam, ErrorPayload};

    #[test]
    fn error_payload_serializes_code_and_nested_params_without_sentences() {
        let payload = ErrorPayload::new("error.watchdog_exhausted")
            .with_text("max_restarts", "3")
            .with_error(
                "reason",
                ErrorPayload::new("error.exit_code").with_text("exit_code", "7"),
            );
        let encoded = serde_json::to_value(&payload).expect("serialize error payload");
        assert_eq!(encoded["code"], "error.watchdog_exhausted");
        assert_eq!(encoded["params"]["max_restarts"], "3");
        assert_eq!(encoded["params"]["reason"]["code"], "error.exit_code");
        assert_eq!(encoded["params"]["reason"]["params"]["exit_code"], "7");
        assert!(matches!(
            payload.params.get("reason"),
            Some(ErrorParam::Error(_))
        ));
    }
}
