use std::fs;
use std::io;
use std::path::Path;

use crate::desktop_copy_generated::ENTRIES;
use crate::desktop_error::{ErrorParam, ErrorPayload};

const LANGUAGE_FILE_NAME: &str = "desktop-language.txt";

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Language {
    #[default]
    ZhCn,
    EnUs,
}

impl Language {
    pub const fn code(self) -> &'static str {
        match self {
            Self::ZhCn => "zh-CN",
            Self::EnUs => "en-US",
        }
    }

    pub fn from_code(value: &str) -> Self {
        let normalized = value.trim().to_ascii_lowercase();
        if normalized.starts_with("en") {
            Self::EnUs
        } else {
            Self::ZhCn
        }
    }

    pub fn from_system_locale() -> Self {
        #[cfg(target_os = "windows")]
        {
            use windows_sys::Win32::Globalization::GetUserDefaultLocaleName;
            let mut buffer = [0u16; 85];
            let written =
                unsafe { GetUserDefaultLocaleName(buffer.as_mut_ptr(), buffer.len() as i32) };
            if written > 0 {
                let len = usize::try_from(written - 1).unwrap_or(0).min(buffer.len());
                let locale = String::from_utf16_lossy(&buffer[..len]);
                return Self::from_code(&locale);
            }
        }
        #[cfg(not(target_os = "windows"))]
        {
            for key in ["LC_ALL", "LC_MESSAGES", "LANG"] {
                if let Ok(value) = std::env::var(key) {
                    if !value.trim().is_empty() {
                        return Self::from_code(&value);
                    }
                }
            }
        }
        Self::default()
    }
}

pub fn text(language: Language, key: &str) -> &str {
    ENTRIES
        .iter()
        .find(|(entry_key, _, _)| *entry_key == key)
        .map(|(_, zh, en)| match language {
            Language::ZhCn => *zh,
            Language::EnUs => *en,
        })
        .unwrap_or(key)
}

fn interpolate_template(template: &str, lookup: impl Fn(&str) -> Option<String>) -> String {
    let mut out = String::with_capacity(template.len());
    let mut rest = template;
    while let Some(open) = rest.find('{') {
        out.push_str(&rest[..open]);
        let after = &rest[open + 1..];
        let Some(close) = after.find('}') else {
            out.push_str(&rest[open..]);
            return out;
        };
        let name = &after[..close];
        if !name.is_empty()
            && name
                .chars()
                .all(|character| character.is_ascii_alphanumeric() || character == '_')
        {
            if let Some(value) = lookup(name) {
                out.push_str(&value);
            } else {
                out.push('{');
                out.push_str(name);
                out.push('}');
            }
        } else {
            out.push('{');
            out.push_str(name);
            out.push('}');
        }
        rest = &after[close + 1..];
    }
    out.push_str(rest);
    out
}

pub fn format_template(template: &str, params: &[(&str, String)]) -> String {
    interpolate_template(template, |name| {
        params
            .iter()
            .find(|(key, _)| *key == name)
            .map(|(_, value)| value.clone())
    })
}

pub fn render_error(language: Language, error: &ErrorPayload) -> String {
    let template = text(language, error.code);
    interpolate_template(template, |name| {
        error.params.get(name).map(|param| match param {
            ErrorParam::Text(value) => value.clone(),
            ErrorParam::Error(nested) => render_error(language, nested),
        })
    })
}

pub fn load_language_file(data_dir: &Path) -> Option<Language> {
    let raw = fs::read_to_string(data_dir.join(LANGUAGE_FILE_NAME)).ok()?;
    let trimmed = raw.trim();
    if trimmed.eq_ignore_ascii_case("zh-CN") {
        Some(Language::ZhCn)
    } else if trimmed.eq_ignore_ascii_case("en-US") {
        Some(Language::EnUs)
    } else {
        None
    }
}

pub fn save_language_file(data_dir: &Path, language: Language) -> io::Result<()> {
    fs::create_dir_all(data_dir)?;
    fs::write(data_dir.join(LANGUAGE_FILE_NAME), language.code())
}

#[cfg(test)]
mod tests {
    use super::{
        format_template, load_language_file, render_error, save_language_file, text, Language,
    };
    use crate::desktop_error::ErrorPayload;

    #[test]
    fn language_codes_normalize_to_the_two_desktop_languages() {
        assert_eq!(Language::from_code("zh-CN"), Language::ZhCn);
        assert_eq!(Language::from_code("en-US"), Language::EnUs);
        assert_eq!(Language::from_code("en"), Language::EnUs);
        assert_eq!(Language::from_code(""), Language::ZhCn);
    }

    #[test]
    fn generated_dictionary_records_each_language_without_falling_back_to_the_key() {
        let key = "boot.stage.starting_gateway";
        let zh = text(Language::ZhCn, key);
        let en = text(Language::EnUs, key);
        assert_ne!(zh, key);
        assert_ne!(en, key);
        assert_ne!(zh, en);
        assert_eq!(text(Language::ZhCn, "missing.key"), "missing.key");
    }

    #[test]
    fn template_interpolation_replaces_generated_placeholders_once() {
        let key = "tray.tooltip.unread";
        let template = text(Language::EnUs, key);
        let rendered = format_template(
            template,
            &[("unread", "2".to_string()), ("armed", "3".to_string())],
        );
        assert_eq!(
            rendered,
            template.replace("{unread}", "2").replace("{armed}", "3")
        );
    }

    #[test]
    fn nested_error_params_render_through_generated_templates() {
        let reason = ErrorPayload::new("error.exit_code").with_text("exit_code", "7");
        let error = ErrorPayload::new("error.watchdog_exhausted")
            .with_text("max_restarts", "3")
            .with_error("reason", reason);
        for language in [Language::ZhCn, Language::EnUs] {
            let rendered = render_error(language, &error);
            assert!(rendered.contains("3"));
            assert!(rendered.contains("7"));
            assert!(!rendered.contains("{reason}"));
        }
    }

    #[test]
    fn language_file_roundtrips_last_known_gateway_language() {
        let dir = std::env::temp_dir().join(format!("prophex-copy-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(load_language_file(&dir), None);
        save_language_file(&dir, Language::EnUs).expect("save language");
        assert_eq!(load_language_file(&dir), Some(Language::EnUs));
        save_language_file(&dir, Language::ZhCn).expect("save language");
        assert_eq!(load_language_file(&dir), Some(Language::ZhCn));
        let _ = std::fs::remove_dir_all(&dir);
    }
}
