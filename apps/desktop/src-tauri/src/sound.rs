/// 与前端共用的单一提示音资源（`apps/web/public/alert-chime.wav`，44.1 kHz 单声道 16-bit PCM）。
/// 编译期嵌入，供 Win32 `PlaySoundW(SND_MEMORY | SND_ASYNC)` 安全异步播放。
#[cfg(target_os = "windows")]
static CHIME_WAV: &[u8] = include_bytes!("../../../web/public/alert-chime.wav");

pub fn play_alert_chime() {
    #[cfg(target_os = "windows")]
    {
        use windows_sys::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT};
        unsafe {
            PlaySoundW(
                CHIME_WAV.as_ptr() as *const u16,
                std::ptr::null_mut(),
                SND_MEMORY | SND_ASYNC | SND_NODEFAULT,
            );
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn the_shared_chime_asset_is_a_pcm_wav() {
        #[cfg(target_os = "windows")]
        {
            assert!(super::CHIME_WAV.starts_with(b"RIFF"));
            assert!(super::CHIME_WAV.windows(4).any(|window| window == b"WAVE"));
        }
    }
}
