"""Order 66: Fall of the Temple (v2.1.0) — Jedi Temple Lightsaber Dojo Procedural SFX Synthesizer.

Synthesizes 4 crisp, film-authentic 44.1 kHz 16-bit mono PCM WAV sound effects for the
Jedi Temple Lightsaber Dojo in `assets/audio/`:

  1. dojo_remote_charge.wav (~0.62 s)
     Marksman-H training remote target-lock & stun-capacitor charge-up whine:
     crisp mechanical aperture tick at 0.0 s followed by an unmistakable rising harmonic
     twin-tone electronic whine (~540 Hz -> 1480 Hz) with gentle FM shimmer and compact
     high-tech emitter shell resonance for immediate VR off-screen spatial localization.

  2. dojo_remote_shot.wav (~0.24 s)
     Signature crisp high-tech training remote stun-bolt laser zap:
     tight 18 ms transient punch + metallic capacitor snap fused into a snappy descending
     laser chirp (2100 Hz -> 340 Hz) and phase-dispersive Star Wars plasma-wire zip —
     lighter, crisper, and distinctly different from Clone DC-15S heavy rifles.

  3. dojo_wave_gong.wav (~2.15 s)
     Serene, resonant Jedi Temple bronze meditation chime / sanctuary gong:
     warm felt mallet strike exciting a rich ~196 Hz (G3) fundamental + authentic
     inharmonic cast-bronze overtones with living doublet beating + soft crystalline
     Kyber shimmer tail decaying cleanly to zero over 2.15 s.

  4. dojo_star_chime.wav (~0.78 s)
     Pure, luminous crystalline Kyber chord chime:
     warm harmonic fifth + octave bell shimmer (587 Hz / 880 Hz / 1175 Hz) with ultra-clean
     quartz-crystal attack, airy harmonic sparkle, and smooth decay for Mastery Star Crystals.

Run with Blender 5.3 bundled Python (`numpy` + stdlib):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_dojo_sfx.py
"""

from __future__ import annotations

import math
import sys
import wave
from pathlib import Path

import numpy as np

SR = 44100
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT


# ==============================================================================
# CORE VECTORIZED DSP PRIMITIVES
# ==============================================================================

def soft_clip(x: np.ndarray, drive: float = 1.0, asym: float = 0.0) -> np.ndarray:
    """Warm odd-symmetric (or gently asymmetric) analog tanh saturation."""
    y = np.tanh((x + asym) * drive) - math.tanh(asym * drive)
    return y / max(1e-6, math.tanh(drive))


def fft_bandpass(x: np.ndarray, f_lo: float, f_hi: float, order: float = 2.4) -> np.ndarray:
    """Zero-phase smooth Butterworth-like spectral bandpass/lowpass/highpass."""
    n = x.size
    if n == 0:
        return x
    pad = min(n, int(SR * 0.06))
    buf = np.pad(x.astype(np.float64), (pad, pad))
    n_fft = 1 << (buf.size - 1).bit_length()
    X = np.fft.rfft(buf, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    gain = np.ones_like(freqs)
    if f_lo > 0.0:
        f_safe = np.maximum(freqs, 1e-3)
        gain *= 1.0 / np.sqrt(1.0 + (f_lo / f_safe) ** (2.0 * order))
    if f_hi > 0.0 and f_hi < SR * 0.49:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / f_hi) ** (2.0 * order))
    y = np.fft.irfft(X * gain, n=n_fft)
    return y[pad:pad + n]


def resonant_bank(
    x: np.ndarray,
    freqs_hz: list[float],
    qs: list[float],
    gains: list[float],
) -> np.ndarray:
    """Parallel 2nd-order resonant cavity/shell filter bank in the FFT domain."""
    n = x.size
    n_fft = 1
    while n_fft < n + int(SR * 0.16):
        n_fft <<= 1
    spec = np.fft.rfft(x.astype(np.float64), n=n_fft)
    f = np.fft.rfftfreq(n_fft, 1.0 / SR)
    H = np.zeros_like(f, dtype=np.complex128)
    for f0, q, g in zip(freqs_hz, qs, gains):
        w = f / max(f0, 1.0)
        H += g * (1j * w / max(q, 0.25)) / (1.0 - w * w + 1j * w / max(q, 0.25))
    return np.fft.irfft(spec * H, n=n_fft)[:n]


def pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(white, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    scale = np.where(freqs > 15.0, 1.0 / np.sqrt(np.maximum(freqs, 15.0)), 1.0 / math.sqrt(15.0))
    scale[0] = 0.0
    y = np.fft.irfft(X * scale, n=n_fft)[:n]
    return y / max(1e-6, float(np.std(y)))


def time_varying_bandpass(x: np.ndarray, freq_curve: np.ndarray, q: float = 2.4) -> np.ndarray:
    """Overlap-add time-varying smooth resonant bandpass."""
    n = x.size
    hop = 256
    win_len = 1024
    win = np.hanning(win_len)
    pad = win_len
    xp = np.pad(x.astype(np.float64), (pad, pad))
    out = np.zeros(xp.size, dtype=np.float64)
    wsum = np.zeros(xp.size, dtype=np.float64)
    freqs = np.fft.rfftfreq(win_len, 1.0 / SR)
    pos = 0
    while pos + win_len <= xp.size:
        center = max(0, min(n - 1, pos + win_len // 2 - pad))
        fc = float(max(40.0, min(SR * 0.44, freq_curve[center])))
        bw = max(24.0, fc / max(0.35, q))
        seg = xp[pos:pos + win_len] * win
        S = np.fft.rfft(seg)
        dist = (freqs - fc) / (bw * 0.65)
        H = 1.0 / np.sqrt(1.0 + dist * dist * dist * dist)
        y_seg = np.fft.irfft(S * H, n=win_len) * win
        out[pos:pos + win_len] += y_seg
        wsum[pos:pos + win_len] += win * win
        pos += hop
    out = out / np.maximum(wsum, 1e-6)
    return out[pad:pad + n]


def coherent_dispersive_zip(
    n: int,
    alpha: float,
    delay_ms: float,
    lo_hz: float = 360.0,
    hi_hz: float = 4200.0,
    phase_offset: float = 0.0,
) -> np.ndarray:
    """Phase-coherent struck guy-wire flexural wave dispersion for authentic Star Wars laser zap."""
    n_fft = 1
    while n_fft < n + int(SR * 0.24):
        n_fft <<= 1
    f = np.fft.rfftfreq(n_fft, 1.0 / SR)
    t0 = delay_ms / 1000.0
    phi = -2.0 * math.pi * (t0 * f + alpha * np.sqrt(np.maximum(f, 1.0))) + phase_offset
    hp = 1.0 / np.sqrt(1.0 + (lo_hz / np.maximum(f, 1.0)) ** 6.0)
    lp = 1.0 / np.sqrt(1.0 + (f / hi_hz) ** 5.0)
    spec = (hp * lp) * np.exp(1j * phi)
    y = np.fft.irfft(spec, n=n_fft)[:n]
    pk = float(np.max(np.abs(y)))
    return y / pk if pk > 1e-9 else y


def temple_reverb(
    x: np.ndarray,
    rt60: float = 0.55,
    wet: float = 0.16,
    predelay_ms: float = 10.0,
    bright: float = 2400.0,
    seed: int = 2100,
) -> np.ndarray:
    """Clean Jedi Temple Dojo marble-sanctuary convolution reverb."""
    rng = np.random.default_rng(seed)
    ir_len = int(SR * min(2.0, rt60 * 1.15))
    ir = np.zeros(ir_len, dtype=np.float64)
    taps = [
        (0.008, 0.50),
        (0.015, -0.40),
        (0.026, 0.32),
        (0.039, -0.24),
        (0.056, 0.17),
        (0.079, -0.12),
    ]
    pre = int(SR * predelay_ms / 1000.0)
    for dt, amp in taps:
        idx = pre + int(dt * SR)
        if idx < ir_len:
            ir[idx] += amp
    t = np.arange(ir_len, dtype=np.float64) / SR
    tail_env = np.exp(-6.9078 * np.maximum(0.0, t - predelay_ms / 1000.0) / max(0.06, rt60))
    tail_env[:pre] = 0.0
    diffuse = rng.standard_normal(ir_len) * tail_env * 0.14
    diffuse = fft_bandpass(diffuse, 65.0, bright, order=1.8)
    ir += diffuse
    ir /= max(1e-6, float(np.sqrt(np.sum(ir * ir))))
    n_out = x.size + ir_len - 1
    n_fft = 1 << (n_out - 1).bit_length()
    conv = np.fft.irfft(np.fft.rfft(x, n=n_fft) * np.fft.rfft(ir, n=n_fft), n=n_fft)[:x.size]
    return x * (1.0 - wet * 0.35) + conv * wet


def fade_edges(x: np.ndarray, fi_ms: float = 1.5, fo_ms: float = 24.0) -> np.ndarray:
    """Smooth raised-cosine fade-in / fade-out so one-shots start and end cleanly at zero."""
    out = x.copy()
    fi = min(int(SR * fi_ms / 1000.0), out.size // 4)
    fo = min(int(SR * fo_ms / 1000.0), out.size // 3)
    if fi > 1:
        out[:fi] *= 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi)))
    if fo > 1:
        out[-fo:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo)))
    out[0] = 0.0
    out[-1] = 0.0
    return out


def write_wav_mono16(name: str, samples: np.ndarray, peak_db: float = -2.2) -> Path:
    """DC-block, scale to clean pre-mastering headroom, and write 44.1 kHz 16-bit mono WAV."""
    s = np.asarray(samples, dtype=np.float64)
    s = s - float(np.mean(s))
    # Guarantee exact zero endpoints after DC subtraction (zero-click safety)
    edge_n = min(16, s.size // 8)
    if edge_n > 1:
        s[:edge_n] *= np.linspace(0.0, 1.0, edge_n)
        s[-edge_n:] *= np.linspace(1.0, 0.0, edge_n)
    s[0] = 0.0
    s[-1] = 0.0
    peak = float(np.max(np.abs(s)))
    if peak > 1e-9:
        target_lin = 10.0 ** (peak_db / 20.0)
        s = s * (target_lin / peak)
    s = np.clip(s, -1.0, 1.0)
    pcm = np.round(s * 32767.0).astype(np.int16)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    rms_db = 20.0 * math.log10(float(np.sqrt(np.mean(s * s))) + 1e-12)
    pk_db = 20.0 * math.log10(float(np.max(np.abs(s))) + 1e-12)
    print(f"SYNTH {path.name:26s} dur={s.size / SR:5.3f}s | rms={rms_db:+6.2f} dBFS | pk={pk_db:+6.2f} dBFS")
    return path


# ==============================================================================
# 1. DOJO REMOTE CHARGE (~0.62 s)
# ==============================================================================

def gen_dojo_remote_charge() -> Path:
    """~0.62 s: Marksman-H training remote aperture tick + rising twin-tone stun-capacitor whine."""
    dur = 0.62
    n = int(round(SR * dur))
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(210101)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Crisp machined mechanical aperture tick at 0.0 s (+ tiny focus-iris micro-detent at 0.015 s)
    def aperture_tick(t0: float, weight: float, base_hz: float, decay: float) -> np.ndarray:
        dt = np.maximum(0.0, t - t0)
        g = (t >= t0).astype(np.float64)
        atk = np.minimum(1.0, dt / 0.00045)
        metallic = (
            0.60 * np.sin(2.0 * math.pi * base_hz * dt) * np.exp(-dt * decay)
            + 0.42 * np.sin(2.0 * math.pi * (base_hz * 2.18) * dt + 0.5) * np.exp(-dt * (decay * 1.35))
            + 0.24 * np.sin(2.0 * math.pi * (base_hz * 3.41) * dt + 1.4) * np.exp(-dt * (decay * 1.85))
        ) * atk * g
        latch_air = fft_bandpass(wn, 1250.0, 4600.0, order=2.0) * np.exp(-dt * (decay * 1.25)) * atk * g
        latch_body = fft_bandpass(pn, 380.0, 1450.0, order=2.0) * np.exp(-dt * (decay * 0.95)) * atk * g
        return soft_clip((metallic * 0.62 + latch_air * 0.65 + latch_body * 0.50) * weight, 1.22)

    tick_1 = aperture_tick(0.0008, 0.96, 960.0, 185.0)
    tick_2 = aperture_tick(0.0145, 0.44, 1340.0, 225.0)
    aperture = tick_1 + tick_2

    # 2. Unmistakable rising harmonic twin-tone stun-capacitor whine (540 Hz -> 1480 Hz)
    t_start = 0.015
    t_peak = 0.572
    u = np.clip((t - t_start) / (t_peak - t_start), 0.0, 1.0)
    active = (t >= t_start).astype(np.float64)

    # Smooth eager capacitor-charge rise curve from 540 Hz to 1480 Hz
    charge_curve = 0.34 * u + 0.66 * (u ** 1.55)
    f_primary = 540.0 + (1480.0 - 540.0) * charge_curve

    # Accelerating gentle telemetry/shimmer LFO (17 Hz -> 33 Hz) for unmistakable high-tech shimmer
    f_lfo = 17.0 + 16.0 * (u ** 1.3)
    ph_lfo = 2.0 * math.pi * np.cumsum(f_lfo) / SR

    # Primary carrier with subtle vibrato & clean harmonic FM shimmer
    f1_inst = f_primary * (1.0 + 0.0085 * np.sin(ph_lfo))
    ph1 = 2.0 * math.pi * np.cumsum(f1_inst) / SR

    # Harmonic twin-tone voice (pure fifth 1.5x with delicate 0.18% analog detune: ~810 -> 2220 Hz)
    f2_inst = f_primary * 1.4982 * (1.0 - 0.0065 * np.sin(ph_lfo + 0.9))
    ph2 = 2.0 * math.pi * np.cumsum(f2_inst) / SR

    # Warm lower octave spatial tracking body (~270 -> 740 Hz) for crisp VR HRTF azimuth localization
    ph_sub = 0.5 * ph1

    # Gentle high-tech FM shimmer (clean sideband gloss, zero aliasing harshness)
    fm_mod = np.sin(2.0 * ph1 + 0.3 * np.sin(ph_lfo))
    fm_idx = 0.14 + 0.18 * (u ** 1.2)

    tone_primary = (
        0.74 * np.sin(ph1 + fm_idx * fm_mod)
        + 0.16 * np.sin(2.0 * ph1 + 0.4)
        + 0.055 * np.sin(3.0 * ph1 + 1.1)
    )
    tone_twin = (
        0.48 * np.sin(ph2 + 0.10 * np.sin(ph1))
        + 0.11 * np.sin(2.0 * ph2 + 0.7)
    )
    tone_body = 0.24 * np.sin(ph_sub)

    # Smooth rising intensity envelope with subtle target-lock pulse cadence & crisp culmination
    atk_whine = np.minimum(1.0, np.maximum(0.0, t - t_start) / 0.036)
    rel_whine = np.exp(-((np.maximum(0.0, t - t_peak)) / 0.016) ** 1.6)
    swell = 0.44 + 0.56 * (u ** 0.92)
    pulse_shimmer = 0.90 + 0.10 * np.sin(ph_lfo)
    whine_env = atk_whine * rel_whine * swell * pulse_shimmer * active

    # Subtle target-lock confirmation crest near peak charge (0.535..0.572 s)
    lock_bump = np.exp(-((t - 0.556) / 0.016) ** 2) * 0.20 * np.sin(ph2)

    whine_raw = (tone_primary + tone_twin + tone_body) * whine_env + lock_bump

    # 3. High-tech metallic training-sphere shell resonance + subtle rising electrostatic air sheen
    shell_res = resonant_bank(
        whine_raw,
        [1040.0, 1760.0, 2680.0],
        [3.4, 4.2, 4.6],
        [0.42, 0.34, 0.22],
    )
    air_track = time_varying_bandpass(pn, np.clip(f_primary * 1.85, 900.0, 3600.0), q=2.8)
    air_layer = air_track * whine_env * 0.11

    mix = aperture * 1.02 + whine_raw * 0.84 + shell_res * 0.24 + air_layer
    mix = soft_clip(mix, 1.12)
    mix = fft_bandpass(mix, 150.0, 5200.0, order=2.6)
    return write_wav_mono16("dojo_remote_charge", fade_edges(mix, 0.6, 36.0), peak_db=-2.0)


# ==============================================================================
# 2. DOJO REMOTE SHOT (~0.24 s)
# ==============================================================================

def gen_dojo_remote_shot() -> Path:
    """~0.24 s: Crisp high-tech Marksman-H stun-bolt laser zap (2100 -> 340 Hz + 18 ms snap punch)."""
    dur = 0.24
    n = int(round(SR * dur))
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(210102)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Tight 18 ms transient punch + metallic high-voltage capacitor discharge snap
    #    (Distinctly lighter & crisper than Clone DC-15S heavy 50 Hz rifle blast!)
    f_pop = 155.0 + 255.0 * np.exp(-t * 145.0)
    ph_pop = 2.0 * math.pi * np.cumsum(f_pop) / SR
    transient_punch = (
        0.78 * np.sin(ph_pop) + 0.26 * np.sin(2.0 * ph_pop + 0.4)
    ) * np.minimum(1.0, t / 0.0005) * np.exp(-t * 110.0)

    cap_spark = fft_bandpass(wn, 1450.0, 5800.0, order=2.0) * np.minimum(1.0, t / 0.0003) * np.exp(-t * 165.0) * 0.95
    cap_imp = wn * np.exp(-t * 210.0)
    cap_imp[:int(SR * 0.004)] *= 2.4
    cap_metallic = resonant_bank(
        cap_imp,
        [1240.0, 2280.0, 3560.0],
        [5.5, 6.2, 5.0],
        [0.85, 0.72, 0.44],
    ) * np.exp(-t * 92.0)

    # 2. Snappy descending stun-bolt laser chirp (2100 Hz -> 340 Hz)
    f_zap = 340.0 + (2100.0 - 340.0) * np.exp(-t * 26.5)
    ph_zap = 2.0 * math.pi * np.cumsum(f_zap) / SR

    # High-voltage FM laser bite concentrated in the initial 40 ms
    fm_env = 0.58 * np.exp(-t * 42.0) + 0.08 * np.exp(-t * 12.0)
    fm_laser = np.sin(1.5 * ph_zap + 0.25)

    chirp_core = (
        0.88 * np.sin(ph_zap + fm_env * fm_laser)
        + 0.34 * np.sin(1.5 * ph_zap + 0.3) * np.exp(-t * 18.0)
        + 0.22 * np.sin(2.0 * ph_zap + 0.8) * np.exp(-t * 22.0)
        + 0.10 * np.sin(3.0 * ph_zap + 1.4) * np.exp(-t * 36.0)
    )
    chirp_env = np.minimum(1.0, t / 0.0011) * np.exp(-t * 14.2)
    chirp_sig = soft_clip(chirp_core * chirp_env, 1.38, asym=0.03)

    # 3. Authentic Ben Burtt dispersive plasma guy-wire laser zip (compact & agile)
    zip1 = coherent_dispersive_zip(n, alpha=2.15, delay_ms=-2.5, lo_hz=380.0, hi_hz=4500.0, phase_offset=0.2)
    zip2 = coherent_dispersive_zip(n, alpha=2.82, delay_ms=4.5, lo_hz=420.0, hi_hz=3600.0, phase_offset=1.7)
    zip_env = np.minimum(1.0, t / 0.0016) * np.exp(-t * 18.5)
    wire_zip = (zip1 * 0.72 + zip2 * 0.38) * zip_env

    # 4. Compact metallic remote emitter resonance + crisp plasma air hiss
    emitter_body = resonant_bank(
        chirp_sig * 0.55 + wire_zip * 0.45,
        [840.0, 1580.0, 2640.0],
        [3.6, 4.4, 4.2],
        [0.40, 0.36, 0.22],
    )
    plasma_air = fft_bandpass(pn, 720.0, 4200.0, order=2.0) * np.minimum(1.0, t / 0.0008) * np.exp(-t * 32.0) * 0.30

    mix = (
        transient_punch * 0.74
        + cap_spark * 0.64
        + cap_metallic * 0.56
        + chirp_sig * 1.05
        + wire_zip * 0.48
        + emitter_body * 0.22
        + plasma_air
    )
    mix = soft_clip(mix, 1.24)
    # Keep reverb ultra-tight here so AudioManager's ECHOING_COMBAT_SFX room sends shine cleanly
    mix = temple_reverb(mix, rt60=0.20, wet=0.09, predelay_ms=6.0, bright=2900.0, seed=210102)
    mix = fft_bandpass(mix, 125.0, 6200.0, order=2.6)
    return write_wav_mono16("dojo_remote_shot", fade_edges(mix, 0.4, 34.0), peak_db=-1.8)


# ==============================================================================
# 3. DOJO WAVE GONG (~2.15 s)
# ==============================================================================

def gen_dojo_wave_gong() -> Path:
    """~2.15 s: Serene Jedi Temple bronze meditation chime / sanctuary gong (~196 Hz + Kyber tail)."""
    dur = 2.15
    n = int(round(SR * dur))
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(210103)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Soft felt-wrapped ceremonial wooden mallet strike (warm, noble, zero harsh clank)
    f_mallet = 94.0 + 48.0 * np.exp(-t * 58.0)
    ph_mallet = 2.0 * math.pi * np.cumsum(f_mallet) / SR
    mallet_body = np.sin(ph_mallet) * np.minimum(1.0, t / 0.0035) * np.exp(-t * 36.0) * 0.46
    mallet_felt = fft_bandpass(pn, 110.0, 740.0, order=2.0) * np.minimum(1.0, t / 0.0025) * np.exp(-t * 54.0) * 0.42
    mallet_rim = fft_bandpass(wn, 950.0, 2900.0, order=2.0) * np.minimum(1.0, t / 0.0012) * np.exp(-t * 115.0) * 0.14
    mallet = mallet_body + mallet_felt + mallet_rim

    # 2. Warm 196 Hz (G3) sanctuary bronze fundamental + authentic inharmonic bronze overtones
    #    Each tuple: (freq_hz, amplitude, decay_per_s, attack_s, phase_rad)
    f0 = 196.0
    bronze_modes: list[tuple[float, float, float, float, float]] = [
        # Sub-octave warm temple sanctuary hum (G2 = 98 Hz)
        (f0 * 0.500, 0.24, 1.35, 0.042, 0.15),
        # Warm 196 Hz fundamental with living 0.68 Hz bronze shell doublet beating
        (f0 * 1.000, 1.00, 1.48, 0.022, 0.00),
        (f0 * 1.0035, 0.44, 1.58, 0.036, 1.25),
        # Authentic cast-bronze inharmonic sanctuary overtones
        (f0 * 1.506, 0.36, 1.92, 0.018, 0.70),   # ~295.2 Hz warm bronze quint
        (f0 * 2.008, 0.44, 2.22, 0.012, 2.10),   # ~393.6 Hz nominal bronze octave
        (f0 * 2.015, 0.18, 2.38, 0.020, 0.40),   # nominal doublet shimmer
        (f0 * 2.416, 0.26, 2.75, 0.009, 1.65),   # ~473.5 Hz classic bell/gong tierce
        (f0 * 2.972, 0.24, 3.10, 0.007, 2.85),   # ~582.5 Hz upper bronze fifth
        (f0 * 3.748, 0.21, 3.65, 0.005, 0.95),   # ~734.6 Hz bright bronze ring
        (f0 * 4.688, 0.15, 4.45, 0.004, 2.35),   # ~918.8 Hz metallic bronze sheen
        (f0 * 5.832, 0.10, 5.60, 0.003, 1.15),   # ~1143 Hz rim brilliance
        (f0 * 7.340, 0.058, 7.40, 0.0025, 0.55), # ~1439 Hz fine metallic kiss
    ]

    bronze = np.zeros(n, dtype=np.float64)
    # Subtle natural bronze pitch-bloom on impact (~0.45% dip settling in 55 ms)
    pitch_bloom = 1.0 - 0.0045 * np.exp(-t * 28.0)
    for freq_hz, amp, decay, atk_s, ph0 in bronze_modes:
        f_inst = freq_hz * pitch_bloom
        phase = ph0 + 2.0 * math.pi * np.cumsum(f_inst) / SR
        atk = 1.0 - np.exp(-t / max(0.001, atk_s))
        bronze += amp * np.sin(phase) * atk * np.exp(-t * decay)

    # Gentle organic acoustic swell (gong bloom peaking gently around ~60 ms)
    bloom_mod = 0.86 + 0.14 * (1.0 - np.exp(-t / 0.055))
    bronze *= bloom_mod

    # 3. Soft crystalline Kyber shimmer tail (consonant G-open-fifth upper crystal mist)
    kyber_freqs = [
        (588.0, 0.21, 1.68, 2.3),   # D5 pure fifth shimmer
        (784.0, 0.18, 1.85, 3.1),   # G5 double octave
        (1176.0, 0.14, 2.08, 4.2),  # D6 airy Kyber crystal ring
        (1568.0, 0.09, 2.40, 5.3),  # G6 luminous upper halo
    ]
    shimmer_atk = (1.0 - np.exp(-np.maximum(0.0, t - 0.035) / 0.14)) * (t >= 0.035)
    kyber = np.zeros(n, dtype=np.float64)
    for idx, (kf, kamp, kdec, klfo) in enumerate(kyber_freqs):
        det = 1.6 + 0.45 * idx
        lfo = 0.78 + 0.22 * np.sin(2.0 * math.pi * klfo * t + idx * 1.1)
        pair = 0.65 * np.sin(2.0 * math.pi * kf * t + idx * 0.8) + 0.35 * np.sin(2.0 * math.pi * (kf + det) * t + idx * 1.9)
        kyber += kamp * pair * lfo * shimmer_atk * np.exp(-t * kdec)

    mix = mallet * 0.65 + bronze * 0.88 + kyber * 0.72
    mix = soft_clip(mix, 1.08)
    mix = temple_reverb(mix, rt60=0.92, wet=0.20, predelay_ms=14.0, bright=2500.0, seed=210103)
    mix = fft_bandpass(mix, 68.0, 4800.0, order=2.4)
    # Clean, graceful decay to exact zero over the final 260 ms
    return write_wav_mono16("dojo_wave_gong", fade_edges(mix, 2.0, 260.0), peak_db=-2.0)


# ==============================================================================
# 4. DOJO STAR CHIME (~0.78 s)
# ==============================================================================

def gen_dojo_star_chime() -> Path:
    """~0.78 s: Pure luminous crystalline Kyber chord chime (587 / 880 / 1175 Hz open fifth + octave)."""
    dur = 0.78
    n = int(round(SR * dur))
    t = np.arange(n, dtype=np.float64) / SR

    # Pure, luminous Kyber harmonic chord (D5 587.33 Hz / A5 880.00 Hz / D6 1174.66 Hz)
    # Subtle 18 ms crystalline bloom stagger so it sparkles musically without feeling slow
    chord_notes: list[tuple[float, float, float, float, float]] = [
        # (freq_hz, onset_s, amp, decay_per_s, beat_hz)
        (587.33, 0.000, 0.70, 4.10, 1.75),  # D5 warm root crystal
        (880.00, 0.018, 0.68, 4.35, 2.25),  # A5 radiant perfect fifth
        (1174.66, 0.036, 0.62, 4.65, 2.85), # D6 luminous upper octave
    ]

    chime = np.zeros(n, dtype=np.float64)
    for idx, (f0, t0, amp, decay, beat_hz) in enumerate(chord_notes):
        dt = np.maximum(0.0, t - t0)
        g = (t >= t0).astype(np.float64)
        # Clean 3.5 ms raised-cosine quartz attack (crisp & luminous, zero click)
        atk = np.minimum(1.0, dt / 0.0035)
        atk = 0.5 * (1.0 - np.cos(math.pi * atk))

        # Pure crystalline bell fundamental + warm slow-beating twin + crystal overtones
        core = (
            0.70 * np.sin(2.0 * math.pi * f0 * dt + idx * 0.4)
            + 0.34 * np.sin(2.0 * math.pi * (f0 + beat_hz) * dt + idx * 1.3)
        ) * np.exp(-dt * decay)

        # Pure harmonic octave glow + delicate quartz-bar bell glint (2.756x decaying quickly)
        oct_glow = 0.24 * np.sin(2.0 * math.pi * (f0 * 2.001) * dt + 0.7) * np.exp(-dt * (decay * 1.48))
        quartz_glint = 0.085 * np.sin(2.0 * math.pi * (f0 * 2.756) * dt + 1.6) * np.exp(-dt * (decay * 3.6))

        chime += amp * (core + oct_glow + quartz_glint) * atk * g

    # Warm lower D4 (293.66 Hz) crystal resonance bed so the chime feels lush & noble
    warm_root_atk = 1.0 - np.exp(-t / 0.014)
    warm_root = 0.11 * np.sin(2.0 * math.pi * 293.66 * t) * warm_root_atk * np.exp(-t * 3.95)

    # Airy Kyber upper harmonic sparkle halo (A6 1760 Hz + D7 2349.3 Hz)
    sparkle_lfo = 0.76 + 0.24 * np.sin(2.0 * math.pi * 7.4 * t + 0.3)
    sparkle_env = np.minimum(1.0, np.maximum(0.0, t - 0.022) / 0.055) * np.exp(-t * 4.85) * (t >= 0.022)
    sparkle = (
        0.16 * np.sin(2.0 * math.pi * 1760.0 * t + 0.5)
        + 0.095 * np.sin(2.0 * math.pi * 2349.32 * t + 1.2)
    ) * sparkle_lfo * sparkle_env

    # Delicate glassy quartz contact ping at onset (tactile crystal reward crispness)
    ping_env = np.minimum(1.0, t / 0.0008) * np.exp(-t * 95.0)
    ping = (
        0.11 * np.sin(2.0 * math.pi * 2349.32 * t)
        + 0.06 * np.sin(2.0 * math.pi * 3520.0 * t + 0.9)
    ) * ping_env

    mix = chime + warm_root + sparkle + ping
    mix = soft_clip(mix, 1.06)
    mix = temple_reverb(mix, rt60=0.40, wet=0.14, predelay_ms=10.0, bright=3400.0, seed=210104)
    mix = fft_bandpass(mix, 180.0, 5600.0, order=2.4)
    return write_wav_mono16("dojo_star_chime", fade_edges(mix, 1.2, 115.0), peak_db=-2.2)


def main() -> int:
    print("=== ORDER 66 (v2.1.0) — DOJO PROCEDURAL AUDIO SYNTHESIS ===")
    gen_dojo_remote_charge()
    gen_dojo_remote_shot()
    gen_dojo_wave_gong()
    gen_dojo_star_chime()
    print("DONE: Generated all 4 Jedi Temple Lightsaber Dojo WAV stems.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
