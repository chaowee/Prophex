use std::fs;
use std::io::{Read, Seek, SeekFrom};
use std::net::TcpListener;
use std::path::Path;

use crate::desktop_error::ErrorPayload;

const LOG_MAX_BYTES: u64 = 10 * 1024 * 1024;
const LOG_TAIL_MAX_BYTES: u64 = 64 * 1024;

pub fn find_available_port(base_port: u16, max_candidates: u16) -> Option<u16> {
    for offset in 0..max_candidates {
        let port = base_port.saturating_add(offset);
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return Some(port);
        }
    }
    None
}

pub fn read_token_file(data_dir: &Path) -> Result<String, ErrorPayload> {
    let token_path = data_dir.join(".token");
    let raw = fs::read_to_string(&token_path).map_err(|error| {
        ErrorPayload::new("error.token_read")
            .with_text("path", token_path.display().to_string())
            .with_text("error", error.to_string())
    })?;
    let trimmed = raw.trim().to_string();
    if trimmed.len() < 12 {
        return Err(ErrorPayload::new("error.token_invalid"));
    }
    Ok(trimmed)
}

pub fn rotate_log_if_needed(log_path: &Path) {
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

pub fn read_log_tail(log_path: &Path, max_lines: usize) -> String {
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
        let missing = read_token_file(&dir).expect_err("missing token must fail");
        assert_eq!(missing.code, "error.token_read");
        assert_eq!(
            missing.params.get("path").cloned(),
            Some(crate::desktop_error::ErrorParam::Text(
                dir.join(".token").display().to_string()
            ))
        );

        fs::write(dir.join(".token"), "short").expect("write short token");
        let invalid = read_token_file(&dir).expect_err("short token must fail");
        assert_eq!(invalid.code, "error.token_invalid");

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
