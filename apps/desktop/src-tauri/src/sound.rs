use std::sync::OnceLock;

/// 与前端 `apps/web/src/ui/lib/alert-sound.ts` 完全同频的零外部依赖双音三角波提示音（587.33 Hz → 880 Hz）。
/// 在进程生命周期内常驻内存，供 Win32 `PlaySoundW(SND_MEMORY | SND_ASYNC)` 安全异步播放。
static CHIME_WAV: OnceLock<Vec<u8>> = OnceLock::new();

fn build_chime_wav() -> Vec<u8> {
    const SAMPLE_RATE: u32 = 44_100;
    const TOTAL_SECONDS: f64 = 0.30;
    let total_samples = (SAMPLE_RATE as f64 * TOTAL_SECONDS) as usize;
    let notes: [(f64, f64, f64); 2] = [(587.33, 0.0, 0.11), (880.0, 0.10, 0.16)];

    let mut pcm: Vec<i16> = Vec::with_capacity(total_samples);
    for i in 0..total_samples {
        let t = i as f64 / SAMPLE_RATE as f64;
        let mut mixed = 0.0_f64;
        for &(freq, offset, duration) in &notes {
            if t < offset || t > offset + duration {
                continue;
            }
            let local = t - offset;
            let phase = (local * freq).fract();
            // 三角波：[-1, 1]
            let tri = 4.0 * (phase - 0.5).abs() - 1.0;
            let attack = 0.015_f64;
            let env = if local < attack {
                local / attack
            } else {
                let decay_t = (local - attack) / (duration - attack).max(0.001);
                (-5.2 * decay_t).exp()
            };
            mixed += tri * env * 0.24;
        }
        let sample = (mixed.clamp(-0.95, 0.95) * i16::MAX as f64) as i16;
        pcm.push(sample);
    }

    let data_bytes = (pcm.len() * 2) as u32;
    let riff_size = 36 + data_bytes;
    let mut wav = Vec::with_capacity((44 + data_bytes) as usize);
    wav.extend_from_slice(b"RIFF");
    wav.extend_from_slice(&riff_size.to_le_bytes());
    wav.extend_from_slice(b"WAVE");
    wav.extend_from_slice(b"fmt ");
    wav.extend_from_slice(&16u32.to_le_bytes()); // PCM chunk size
    wav.extend_from_slice(&1u16.to_le_bytes()); // PCM format
    wav.extend_from_slice(&1u16.to_le_bytes()); // mono
    wav.extend_from_slice(&SAMPLE_RATE.to_le_bytes());
    wav.extend_from_slice(&(SAMPLE_RATE * 2).to_le_bytes()); // byte rate
    wav.extend_from_slice(&2u16.to_le_bytes()); // block align
    wav.extend_from_slice(&16u16.to_le_bytes()); // bits per sample
    wav.extend_from_slice(b"data");
    wav.extend_from_slice(&data_bytes.to_le_bytes());
    for s in pcm {
        wav.extend_from_slice(&s.to_le_bytes());
    }
    wav
}

pub fn play_alert_chime() {
    let wav = CHIME_WAV.get_or_init(build_chime_wav);
    #[cfg(target_os = "windows")]
    {
        use windows_sys::Win32::Media::Audio::{
            PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT,
        };
        unsafe {
            PlaySoundW(
                wav.as_ptr() as *const u16,
                std::ptr::null_mut(),
                SND_MEMORY | SND_ASYNC | SND_NODEFAULT,
            );
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        let _ = wav.len();
    }
}
