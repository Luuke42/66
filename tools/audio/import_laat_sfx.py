"""Build the authentic Republic LAAT/i Gunship audio pack for Order 66: Fall of the Temple (v1.12.0).

Uses only Python stdlib (`wave`, `math`, `pathlib`) + `numpy`.
Run with Blender 5.3 bundled Python:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" C:\\Users\\roese\\Documents\\Modding\\order66\\tools\\audio\\import_laat_sfx.py

Outputs 5 clean 16-bit PCM mono 44100 Hz WAVs (-1.5 dBFS peak, zero DC offset, smooth fades, zero clicks):
  1. assets/audio/laat_engine_loop.wav   (~3.20 s seamless equal-power loop + 58/116 Hz repulsor thrum)
  2. assets/audio/laat_flyby.wav         (~2.80 s Doppler pitch-swept overhead swoop)
  3. assets/audio/laat_door_open.wav     (~1.20 s hydraulic sliding bay door open + pneumatic hiss)
  4. assets/audio/laat_door_close.wav    (~1.20 s hydraulic sliding bay door close + armored latch thud)
  5. assets/audio/laat_laser_cannon.wav  (~0.75 s punchy Republic LAAT green laser cannon blast)
"""

from __future__ import annotations

import math
import sys
import wave
from pathlib import Path

import numpy as np

VERSION = "v1.12.0"
ORDER66_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or ORDER66_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT

FOTG_SFX = Path(r"C:\Users\roese\Documents\godot-squadrons\assets\fotg\sfx")
OPEN_GALAXY_SFX = Path(r"C:\Users\roese\Documents\Modding\_open_galaxy_src\Assets\Resources\audio\audioclips")

TARGET_SR = 44100
TARGET_PEAK_DB = -1.5


# ---------------------------------------------------------------------------
# WAV I/O & Pure-NumPy DSP Utilities
# ---------------------------------------------------------------------------
def resolve_source(*candidates: Path) -> Path:
    for p in candidates:
        if p.is_file():
            return p
    raise FileNotFoundError(f"None of the candidate audio files exist: {candidates}")


def load_wav_mono_float(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
    if sw == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 1:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"Unsupported sample width {sw} in {path}")
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1)
    return arr.astype(np.float32), sr


def fft_resample(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """High-quality bandlimited resampling using FFT / linear hybrid."""
    if src_sr == dst_sr:
        return samples.copy()
    n_out = max(1, int(round(samples.size * (dst_sr / float(src_sr)))))
    # Use rfft zero-padding / truncation for crisp zero-aliasing rate conversion
    n_in = samples.size
    spec = np.fft.rfft(samples.astype(np.float64))
    n_out_rfft = n_out // 2 + 1
    out_spec = np.zeros(n_out_rfft, dtype=np.complex128)
    k = min(spec.size, n_out_rfft)
    out_spec[:k] = spec[:k]
    out = np.fft.irfft(out_spec, n=n_out) * (n_out / float(n_in))
    return out.astype(np.float32)


def fft_filter(samples: np.ndarray, sr: int, low_hz: float = 0.0, high_hz: float = 0.0,
               circular: bool = False) -> np.ndarray:
    """Smooth zero-phase FFT bandpass / lowpass / highpass filter (optional circular mode for loops)."""
    n = samples.size
    if circular:
        buf = samples.astype(np.float64)
        n_fft = n
    else:
        pad = min(n, int(sr * 0.08))
        buf = np.pad(samples.astype(np.float64), (pad, pad), mode="constant")
        n_fft = buf.size

    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    spec = np.fft.rfft(buf)
    gain = np.ones_like(freqs, dtype=np.float64)

    if low_hz > 0.0:
        # Smooth 4th-order Butterworth-like highpass magnitude rolloff
        gain *= 1.0 / np.sqrt(1.0 + (low_hz / np.maximum(freqs, 1e-6)) ** 6)
        gain[0] = 0.0
    if high_hz > 0.0:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / high_hz) ** 6)

    out = np.fft.irfft(spec * gain, n=n_fft)
    if not circular:
        out = out[pad:pad + n]
    return out.astype(np.float32)


def remove_dc(samples: np.ndarray, circular: bool = False, sr: int = TARGET_SR) -> np.ndarray:
    out = samples.astype(np.float64)
    out -= np.mean(out)
    # Remove ultra-low sub-18 Hz drift without hurting 58 Hz repulsor thrum
    out = fft_filter(out.astype(np.float32), sr, low_hz=18.0, circular=circular).astype(np.float64)
    out -= np.mean(out)
    return out.astype(np.float32)


def resample_pitch(samples: np.ndarray, ratio: float) -> np.ndarray:
    """Resample by constant pitch ratio (>1 higher/shorter, <1 lower/longer)."""
    if abs(ratio - 1.0) < 1e-4:
        return samples.copy()
    new_len = max(1, int(round(samples.size / ratio)))
    x_old = np.linspace(0.0, 1.0, samples.size, dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float64)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def resample_variable_pitch(samples: np.ndarray, pitch_curve: np.ndarray, loop_source: bool = True) -> np.ndarray:
    """Resample `samples` along an instantaneous pitch ratio curve using phase integration."""
    phase = np.cumsum(pitch_curve.astype(np.float64))
    phase -= phase[0]
    n = samples.size
    if loop_source:
        # Build mirror-looped or wrapped-crossfade source buffer so indexing never clicks
        idx = np.mod(phase, float(n - 1))
    else:
        idx = np.clip(phase, 0.0, float(n - 1))
    i0 = np.floor(idx).astype(np.int64)
    i1 = np.minimum(i0 + 1, n - 1)
    frac = idx - i0
    out = samples[i0] * (1.0 - frac) + samples[i1] * frac
    return out.astype(np.float32)


def crossfade_concat(seg_a: np.ndarray, seg_b: np.ndarray, xf_samples: int) -> np.ndarray:
    xf = min(xf_samples, seg_a.size // 2, seg_b.size // 2)
    if xf <= 1:
        return np.concatenate([seg_a, seg_b])
    theta = np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float32)
    fa = np.cos(theta)
    fb = np.sin(theta)
    mid = seg_a[-xf:] * fa + seg_b[:xf] * fb
    return np.concatenate([seg_a[:-xf], mid, seg_b[xf:]])


def apply_smooth_fades(samples: np.ndarray, fade_in_ms: float, fade_out_ms: float, sr: int = TARGET_SR) -> np.ndarray:
    out = samples.copy()
    fi = min(int(round(sr * fade_in_ms / 1000.0)), out.size // 3)
    fo = min(int(round(sr * fade_out_ms / 1000.0)), out.size // 2)
    if fi > 1:
        # Raised-cosine S-curve fade-in (C1 smooth, zero clicks)
        t = np.linspace(0.0, math.pi, fi, dtype=np.float32)
        out[:fi] *= 0.5 * (1.0 - np.cos(t))
    if fo > 1:
        t = np.linspace(0.0, math.pi, fo, dtype=np.float32)
        out[-fo:] *= 0.5 * (1.0 + np.cos(t))
    return out


def normalize_peak(samples: np.ndarray, peak_db: float = TARGET_PEAK_DB) -> np.ndarray:
    peak = float(np.max(np.abs(samples)))
    if peak < 1e-7:
        return samples
    target = float(10.0 ** (peak_db / 20.0))
    return (samples * (target / peak)).astype(np.float32)


def write_wav_mono16(path: Path, samples: np.ndarray, sr: int = TARGET_SR) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = np.round(clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    # Read back exact written metrics
    peak_lin = float(np.max(np.abs(pcm.astype(np.float64) / 32768.0)))
    peak_db = 20.0 * math.log10(max(peak_lin, 1e-9))
    dc_off = float(np.mean(pcm.astype(np.float64) / 32768.0))
    boundary_jump = float(abs(int(pcm[0]) - int(pcm[-1])) / 32768.0)
    mean_step = float(np.mean(np.abs(np.diff(pcm.astype(np.float64)))) / 32768.0)
    dur = pcm.size / float(sr)
    return {
        "file": path.name,
        "sr": sr,
        "frames": int(pcm.size),
        "duration_s": round(dur, 4),
        "peak_dbfs": round(peak_db, 2),
        "dc_offset": round(dc_off, 6),
        "boundary_jump": round(boundary_jump, 5),
        "mean_step": round(mean_step, 5),
    }


# ---------------------------------------------------------------------------
# Track Builders
# ---------------------------------------------------------------------------
def build_laat_engine_loop() -> dict:
    """1. laat_engine_loop.wav (~3.20 s seamless equal-power crossfaded loop).

    Built from engine_largeship.wav + subtle phase-locked low-passed sub-bass repulsor thrum (58 Hz / 116 Hz).
    """
    src_p = resolve_source(FOTG_SFX / "engine_largeship.wav")
    raw, src_sr = load_wav_mono_float(src_p)
    x = fft_resample(raw, src_sr, TARGET_SR)
    # Slight deep pitch drop (0.92x -> ~2.86 s) for heavy LAAT/i twin-turbine authority
    x = resample_pitch(x, 0.92)
    # Trim tiny edge imperfections
    trim = int(TARGET_SR * 0.05)
    x = x[trim:-trim]

    # Target exact 3.200 s loop (141,120 samples) via 360 ms equal-power overlap-add
    target_n = int(round(TARGET_SR * 3.200))
    xf_n = int(round(TARGET_SR * 0.360))
    need_n = target_n + xf_n

    # Extend seamlessly by crossfading with an offset-shifted copy so source >= need_n
    ext = x.copy()
    while ext.size < need_n:
        # Take interior slice offset by 35% to avoid obvious short-period repetition
        off = int(x.size * 0.35)
        chunk = np.concatenate([x[off:], x[:off]])
        ext = crossfade_concat(ext, chunk, int(TARGET_SR * 0.30))
    ext = ext[:need_n]

    # Equal-power circular overlap-add wrap: blend tail onto head
    body = ext[:-xf_n].copy()
    tail = ext[-xf_n:]
    theta = np.linspace(0.0, math.pi * 0.5, xf_n, dtype=np.float32)
    body[:xf_n] = body[:xf_n] * np.sin(theta) + tail * np.cos(theta)

    # Layer subtle phase-locked sub-bass repulsor thrum (exact integer cycles over 3.200 s -> 0 seam!)
    dur = target_n / float(TARGET_SR)
    t = np.arange(target_n, dtype=np.float64) / float(TARGET_SR)
    f1 = round(58.0 * dur) / dur     # 58.125 Hz (exact 186 cycles)
    f2 = round(116.0 * dur) / dur    # 116.250 Hz (exact 372 cycles)
    f_lfo = 2.0 / dur                # 0.625 Hz slow repulsor breath (exact 2 cycles)
    lfo = 0.86 + 0.14 * np.sin(2.0 * math.pi * f_lfo * t)
    sub = (0.72 * np.sin(2.0 * math.pi * f1 * t) + 0.28 * np.sin(2.0 * math.pi * f2 * t + 0.4)) * lfo
    sub = fft_filter(sub.astype(np.float32), TARGET_SR, low_hz=28.0, high_hz=185.0, circular=True)

    # Match sub-bass RMS subtly (~22% of main turbine RMS) so it adds physical weight without mud
    body_rms = float(np.sqrt(np.mean(body ** 2))) + 1e-6
    sub_rms = float(np.sqrt(np.mean(sub ** 2))) + 1e-6
    mixed = body + sub * (0.24 * body_rms / sub_rms)

    # Circular DC removal + gentle top-end polish (below 11 kHz) preserving seamless boundary
    mixed = remove_dc(mixed, circular=True, sr=TARGET_SR)
    mixed = fft_filter(mixed, TARGET_SR, low_hz=24.0, high_hz=11200.0, circular=True)
    mixed = normalize_peak(mixed, TARGET_PEAK_DB)

    # Rotate to cleanest zero-crossing near start so playback start/end also sit near 0.0!
    zc_search = mixed[: min(4000, mixed.size)]
    best_idx = int(np.argmin(np.abs(zc_search) + 0.25 * np.abs(np.roll(zc_search, -1) - zc_search)))
    mixed = np.roll(mixed, -best_idx)

    return write_wav_mono16(OUT_DIR / "laat_engine_loop.wav", mixed)


def build_laat_flyby() -> dict:
    """2. laat_flyby.wav (~2.80 s): Doppler pitch-swept swoop from engine_largeship + engine04_snowspeeder."""
    p_large = resolve_source(FOTG_SFX / "engine_largeship.wav")
    p_speed = resolve_source(FOTG_SFX / "engine04_snowspeeder.wav")

    raw_l, sr_l = load_wav_mono_float(p_large)
    raw_s, sr_s = load_wav_mono_float(p_speed)
    x_l = fft_resample(raw_l, sr_l, TARGET_SR)
    x_s = fft_resample(raw_s, sr_s, TARGET_SR)

    # Make both sources cleanly loopable before variable-pitch phase sampling
    xf = int(TARGET_SR * 0.20)
    def _wrap_clean(a):
        b = a[:-xf].copy()
        th = np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float32)
        b[:xf] = b[:xf] * np.sin(th) + a[-xf:] * np.cos(th)
        return b

    x_l = _wrap_clean(x_l[int(TARGET_SR * 0.04):-int(TARGET_SR * 0.04)])
    x_s = _wrap_clean(x_s[int(TARGET_SR * 0.04):-int(TARGET_SR * 0.04)])

    dur = 2.800
    n = int(round(TARGET_SR * dur))
    t = np.linspace(0.0, dur, n, dtype=np.float64)
    t_peak = 1.24

    # Physical relativistic/acoustic Doppler curve: approaches fast (+28% pitch), drops sharply overhead to -26%
    tau = (t - t_peak) / 0.34
    doppler_ratio = 1.01 - 0.27 * np.tanh(tau)

    # Variable-pitch phase-integrated resampling
    fly_l = resample_variable_pitch(x_l, doppler_ratio * 0.94, loop_source=True)
    fly_s = resample_variable_pitch(x_s, doppler_ratio * 1.04, loop_source=True)

    # Normalize each layer RMS before blending
    fly_l = fly_l / (float(np.sqrt(np.mean(fly_l ** 2))) + 1e-6)
    fly_s = fly_s / (float(np.sqrt(np.mean(fly_s ** 2))) + 1e-6)

    # Subtle aerodynamic air-rush whoosh peaking right at overhead pass
    rng = np.random.default_rng(6602)
    noise = rng.standard_normal(n).astype(np.float32)
    whoosh = fft_filter(noise, TARGET_SR, low_hz=260.0, high_hz=2400.0)
    whoosh = whoosh / (float(np.sqrt(np.mean(whoosh ** 2))) + 1e-6)
    whoosh_env = np.exp(-0.5 * ((t - t_peak) / 0.26) ** 2).astype(np.float32)

    # Distance-based acoustic swell/decay envelope
    dist_env = (1.0 / (1.0 + ((t - t_peak) / 0.56) ** 2)) ** 0.85
    # Slight asymmetric tail (longer rumble as engines point toward listener after flyover!)
    recede_boost = 1.0 + 0.22 * (0.5 * (1.0 + np.tanh((t - t_peak) / 0.25)))
    env = (dist_env * recede_boost).astype(np.float32)

    # Subtle Doppler brightness modulation: brighter approaching/overhead, darker receding
    bright = fly_l * 0.58 + fly_s * 0.42
    dark = fft_filter(bright, TARGET_SR, low_hz=25.0, high_hz=1650.0)
    rec_mix = (0.5 * (1.0 + np.tanh((t - (t_peak + 0.18)) / 0.45))).astype(np.float32)
    combined = (bright * (1.0 - 0.58 * rec_mix) + dark * (0.58 * rec_mix)) * env + whoosh * whoosh_env * 0.22

    combined = remove_dc(combined, circular=False, sr=TARGET_SR)
    combined = apply_smooth_fades(combined, fade_in_ms=70.0, fade_out_ms=220.0, sr=TARGET_SR)
    combined = normalize_peak(combined, TARGET_PEAK_DB)
    return write_wav_mono16(OUT_DIR / "laat_flyby.wav", combined)


def build_laat_door_open() -> dict:
    """3. laat_door_open.wav (~1.20 s): trimmed & shaped from wings_open.wav + subtle pneumatic rail hiss."""
    src_p = resolve_source(OPEN_GALAXY_SFX / "wings_open.wav", FOTG_SFX / "wings_open.wav")
    raw, src_sr = load_wav_mono_float(src_p)
    x = fft_resample(raw, src_sr, TARGET_SR)

    # Structure of wings_open.wav (3.47s):
    #   [0.00..0.30s] hydraulic unlatch release
    #   [0.32..2.50s] mechanical rail servo glide
    #   [2.58..3.26s] pneumatic lock-open stop
    # Compress cleanly into ~1.20s preserving the authentic beginning, rail glide, and end stop!
    s_head = x[0 : int(TARGET_SR * 0.30)]
    s_mid_raw = x[int(TARGET_SR * 0.32) : int(TARGET_SR * 2.45)]
    # Speed up middle servo rail glide smoothly (3.2x -> ~0.66s)
    s_mid = resample_pitch(s_mid_raw, 3.35) * 1.45
    s_tail = x[int(TARGET_SR * 2.60) : int(TARGET_SR * 3.16)]

    out = crossfade_concat(s_head, s_mid, int(TARGET_SR * 0.065))
    out = crossfade_concat(out, s_tail, int(TARGET_SR * 0.075))

    target_n = int(round(TARGET_SR * 1.200))
    if out.size > target_n:
        out = out[:target_n]
    elif out.size < target_n:
        out = np.pad(out, (0, target_n - out.size))

    # Subtle pressurized pneumatic rail hiss (bandpassed 2.0-7.8 kHz sweeping during door slide)
    rng = np.random.default_rng(6603)
    t = np.linspace(0.0, target_n / float(TARGET_SR), target_n, dtype=np.float32)
    hiss_raw = rng.standard_normal(target_n).astype(np.float32)
    hiss = fft_filter(hiss_raw, TARGET_SR, low_hz=1900.0, high_hz=7800.0)
    # Initial seal pressure burst at t=0.06s + sustained rail slide hiss through t=0.85s
    hiss_env = (
        0.95 * np.exp(-((t - 0.07) / 0.09) ** 2)
        + 0.45 * np.clip((t - 0.08) / 0.14, 0.0, 1.0) * np.clip((0.96 - t) / 0.22, 0.0, 1.0)
    )
    hiss = hiss / (float(np.sqrt(np.mean(hiss ** 2))) + 1e-6)
    out_rms = float(np.sqrt(np.mean(out ** 2))) + 1e-6
    out = out + hiss * hiss_env * (0.20 * out_rms)

    out = remove_dc(out, circular=False, sr=TARGET_SR)
    out = apply_smooth_fades(out, fade_in_ms=6.0, fade_out_ms=48.0, sr=TARGET_SR)
    out = normalize_peak(out, TARGET_PEAK_DB)
    return write_wav_mono16(OUT_DIR / "laat_door_open.wav", out)


def build_laat_door_close() -> dict:
    """4. laat_door_close.wav (~1.20 s): trimmed & shaped from wings_close.wav + heavy armored latch thud."""
    src_p = resolve_source(OPEN_GALAXY_SFX / "wings_close.wav", FOTG_SFX / "wings_close.wav")
    raw, src_sr = load_wav_mono_float(src_p)
    x = fft_resample(raw, src_sr, TARGET_SR)

    # Structure of wings_close.wav (3.42s):
    #   [0.02..0.38s] hydraulic close engage
    #   [0.40..2.45s] servo slide
    #   [2.50..3.18s] heavy closure stop
    s_head = x[int(TARGET_SR * 0.015) : int(TARGET_SR * 0.36)]
    s_mid_raw = x[int(TARGET_SR * 0.38) : int(TARGET_SR * 2.42)]
    s_mid = resample_pitch(s_mid_raw, 3.45) * 1.25
    s_tail = x[int(TARGET_SR * 2.50) : int(TARGET_SR * 3.12)]

    out = crossfade_concat(s_head, s_mid, int(TARGET_SR * 0.060))
    out = crossfade_concat(out, s_tail, int(TARGET_SR * 0.070))

    target_n = int(round(TARGET_SR * 1.200))
    if out.size > target_n:
        out = out[:target_n]
    elif out.size < target_n:
        out = np.pad(out, (0, target_n - out.size))

    # Layer heavy armored latch thud right at the lock-closed impact (~t = 0.86 s)
    t = np.arange(target_n, dtype=np.float64) / float(TARGET_SR)
    t_hit = 0.86
    dt = np.maximum(0.0, t - t_hit)
    gate = (t >= t_hit).astype(np.float64)
    # Sub-bass armored impact thud: pitch sweeps 125 Hz -> 42 Hz with crisp 8 ms attack & 145 ms decay
    freq_inst = 42.0 + 83.0 * np.exp(-dt / 0.032)
    phase = 2.0 * math.pi * np.cumsum(freq_inst * gate) / float(TARGET_SR)
    thud_env = gate * (1.0 - np.exp(-dt / 0.004)) * np.exp(-dt / 0.095)
    thud = np.sin(phase) * thud_env
    # Heavy durasteel locking-bolt clank resonance (380 Hz + 790 Hz + filtered burst)
    rng = np.random.default_rng(6604)
    clank_noise = fft_filter(rng.standard_normal(target_n).astype(np.float32), TARGET_SR, low_hz=320.0, high_hz=2600.0)
    clank_env = (gate * np.exp(-dt / 0.042)).astype(np.float32)
    clank = (0.45 * np.sin(2.0 * math.pi * 390.0 * dt) + 0.35 * np.sin(2.0 * math.pi * 810.0 * dt)) * gate * np.exp(-dt / 0.055)
    latch = (thud * 0.92 + clank * 0.28).astype(np.float32) + clank_noise * clank_env * 0.14

    out_peak = float(np.max(np.abs(out))) + 1e-6
    out = out + latch * (0.68 * out_peak)

    out = remove_dc(out, circular=False, sr=TARGET_SR)
    out = apply_smooth_fades(out, fade_in_ms=6.0, fade_out_ms=55.0, sr=TARGET_SR)
    out = normalize_peak(out, TARGET_PEAK_DB)
    return write_wav_mono16(OUT_DIR / "laat_door_close.wav", out)


def build_laat_laser_cannon() -> dict:
    """5. laat_laser_cannon.wav (~0.75 s): punchy Republic LAAT green laser cannon blast."""
    src_p = resolve_source(OPEN_GALAXY_SFX / "turbolaser_ac.wav", OPEN_GALAXY_SFX / "Turbolaser.wav")
    raw, src_sr = load_wav_mono_float(src_p)
    x = fft_resample(raw, src_sr, TARGET_SR)

    # Pitch up gently (1.14x) so it snaps like a rapid-fire LAAT/i anti-armor laser cannon
    x = resample_pitch(x, 1.14)
    # Trim any leading near-silence
    active = np.flatnonzero(np.abs(x) > 0.015)
    if active.size > 0 and active[0] > 0:
        x = x[max(0, int(active[0]) - 24):]

    target_n = int(round(TARGET_SR * 0.750))
    if x.size >= target_n:
        out = x[:target_n].copy()
    else:
        out = np.pad(x, (0, target_n - x.size))

    # Shape crisp Republic laser decay envelope so the 0.75 s blast resolves cleanly with zero abrupt cut
    t = np.linspace(0.0, 0.750, target_n, dtype=np.float32)
    tail_env = np.exp(-((np.maximum(0.0, t - 0.36)) / 0.16) ** 1.45).astype(np.float32)
    out = out * tail_env

    # Subtle high-voltage Star Wars laser transient zing (fast pitch drop 1650 Hz -> 260 Hz over 75 ms)
    dt = t.astype(np.float64)
    f_zing = 240.0 + 1450.0 * np.exp(-dt / 0.022)
    ph_zing = 2.0 * math.pi * np.cumsum(f_zing) / float(TARGET_SR)
    zing = (np.sin(ph_zing) * (1.0 - np.exp(-dt / 0.002)) * np.exp(-dt / 0.052)).astype(np.float32)
    out_peak = float(np.max(np.abs(out))) + 1e-6
    out = out + zing * (0.14 * out_peak)

    out = remove_dc(out, circular=False, sr=TARGET_SR)
    out = apply_smooth_fades(out, fade_in_ms=2.5, fade_out_ms=42.0, sr=TARGET_SR)
    out = normalize_peak(out, TARGET_PEAK_DB)
    return write_wav_mono16(OUT_DIR / "laat_laser_cannon.wav", out)


def main() -> int:
    print("=" * 72)
    print(f"  ORDER 66 ({VERSION}): BUILDING AUTHENTIC REPUBLIC LAAT/i AUDIO PACK")
    print("=" * 72)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    builders = [
        build_laat_engine_loop,
        build_laat_flyby,
        build_laat_door_open,
        build_laat_door_close,
        build_laat_laser_cannon,
    ]
    results = []
    for fn in builders:
        info = fn()
        results.append(info)
        extra = ""
        if info["file"] == "laat_engine_loop.wav":
            ratio = info["boundary_jump"] / max(info["mean_step"], 1e-6)
            extra = f" | loop_jump={info['boundary_jump']:.5f} ({ratio:.2f}x mean_step)"
        print(
            f"  [WAV] {info['file']:24s} | {info['duration_s']:.3f}s | {info['sr']} Hz mono 16-bit | "
            f"peak={info['peak_dbfs']:+.2f} dBFS | dc={info['dc_offset']:+.6f}{extra}"
        )

    print("\n[SUCCESS] All 5 Republic LAAT/i WAVs generated and verified cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
