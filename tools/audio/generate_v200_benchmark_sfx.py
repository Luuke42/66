"""Order 66: Fall of the Temple (v2.0.0) — AAA Benchmark Procedural SFX Synthesizer.

Synthesizes 17 cinema-grade 44.1 kHz 16-bit PCM mono WAV SFX across the three v2.0.0
gameplay pillars (Synapse Telekinesis, Jedi: Fallen Order Dueling, The Division Ballistics):

  Synapse Telekinesis & Force Sub-Bass (strict 28-340 Hz, ZERO shrill highs):
    1. force_tk_lock.wav           (~0.095 s) Magnetic sub-thump (58->36 Hz) + low 140 Hz vacuum pull click
    2. force_crush_build_loop.wav  (2.200 s)  Seamless loop: 28/42/64 Hz phase-beating sub-pressure + <=300 Hz structural groan
    3. force_whip_throw.wav        (~0.320 s) 95->34 Hz sub-bass compression tear + low air-pressure boom (<=340 Hz)
    4. force_wall_splat.wav        (~0.420 s) Seismic 48 Hz body-into-marble sub-thud + dense stone/plastoid crunch

  Jedi: Fallen Order Melee Dueling & Precision Evasion:
    5. saber_parry_golden.wav      (~0.460 s) Warm bronze/titanium bell-clang (480/890/1420/2080 Hz) + 65 Hz punch + Kyber bloom
    6. saber_guard_break.wav       (~0.520 s) Overloaded plasma discharge drop + 42 Hz sub-collapse + metallic buckle crack
    7. saber_unblockable_warn.wav  (~0.560 s) Ominous low crimson-surge horn/sub swell (55->115->48 Hz) + dark growl (<=480 Hz)
    8. force_precision_evade.wav   (~0.340 s) Silky sub-bass time-slip drop (110->38 Hz) + low-passed Force whoosh (<=650 Hz)
    9. saber_whoosh_loop.wav       (1.600 s)  Seamless loop: continuous plasma air-shear chorus (110..620 Hz) for Doppler blade speed
   10. saber_ground_stab.wav       (~0.400 s) 68 Hz seismic plunge impact + hot plasma-into-stone fissure hiss (<=2.4 kHz)

  The Division Ballistics, Suppression & Tactical Foley (warm body rolled off above ~3.5 kHz):
   11. blaster_whiz_near_1.wav     (~0.160 s) Supersonic plasma snap-crack + Doppler low whoosh (90..2600 Hz)
   12. blaster_whiz_near_2.wav     (~0.170 s) Distinct lower/broader timbre variation of plasma snap-whiz
   13. bolt_impact_stone_1.wav     (~0.190 s) Granite/marble chip crack + warm plasma sizzle
   14. bolt_impact_stone_2.wav     (~0.200 s) Metallic/stone ricochet impact variation
   15. armor_plate_break.wav       (~0.340 s) Division-style plastoid composite plate shatter + crisp snap crack + low thump
   16. cover_snap_armor.wav        (~0.210 s) Clone plastoid shoulder/knee thud against stone + heavy webbing rustle
   17. grenade_pin_pull.wav        (~0.180 s) Crisp mechanical thermal-detonator thumb-switch click + low arming prime hum

Run with Blender 5.3 bundled Python (`numpy` + stdlib):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_v200_benchmark_sfx.py
"""

from __future__ import annotations

import argparse
import math
import sys
import wave
from pathlib import Path
from typing import Callable

import numpy as np

SR = 44100
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT


# ==============================================================================
# CORE VECTORIZED DSP PRIMITIVES (NumPy FFT / Modal / Resonant / Loop Engine)
# ==============================================================================

def soft_clip(x: np.ndarray, drive: float = 1.0, asym: float = 0.0) -> np.ndarray:
    """Warm odd-symmetric (or subtly asymmetric) analog tanh saturation."""
    y = np.tanh((x + asym) * drive) - math.tanh(asym * drive)
    return y / max(1e-6, math.tanh(drive))


def fft_bandpass(x: np.ndarray, f_lo: float, f_hi: float, order: float = 2.5, circular: bool = False) -> np.ndarray:
    """Zero-phase smooth Butterworth-like spectral bandpass/lowpass/highpass.

    When `circular=True`, filters at the exact signal length so mathematically
    periodic seamless loops incur zero boundary edge artifacts.
    """
    n = x.size
    if n == 0:
        return x
    if circular:
        n_fft = n
        buf = x.astype(np.float64)
    else:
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
    if circular:
        return y[:n]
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


def brown_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(white, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    scale = np.where(freqs > 18.0, 1.0 / np.maximum(freqs, 18.0), 1.0 / 18.0)
    scale[0] = 0.0
    y = np.fft.irfft(X * scale, n=n_fft)[:n]
    return y / max(1e-6, float(np.std(y)))


def time_varying_bandpass(x: np.ndarray, freq_curve: np.ndarray, q: float = 2.0) -> np.ndarray:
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
        fc = float(max(24.0, min(SR * 0.44, freq_curve[center])))
        bw = max(16.0, fc / max(0.35, q))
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


def temple_reverb(
    x: np.ndarray,
    rt60: float = 0.55,
    wet: float = 0.18,
    predelay_ms: float = 12.0,
    bright: float = 1800.0,
    seed: int = 2001,
) -> np.ndarray:
    """Warm dark Jedi Temple marble-hall convolution reverb."""
    rng = np.random.default_rng(seed)
    ir_len = int(SR * min(2.0, rt60 * 1.15))
    ir = np.zeros(ir_len, dtype=np.float64)
    taps = [(0.009, 0.52), (0.017, -0.42), (0.029, 0.34), (0.044, -0.25), (0.064, 0.18), (0.088, -0.13)]
    pre = int(SR * predelay_ms / 1000.0)
    for dt, amp in taps:
        idx = pre + int(dt * SR)
        if idx < ir_len:
            ir[idx] += amp
    t = np.arange(ir_len) / SR
    tail_env = np.exp(-6.9078 * np.maximum(0.0, t - predelay_ms / 1000.0) / max(0.08, rt60))
    tail_env[:pre] = 0.0
    diffuse = rng.standard_normal(ir_len) * tail_env * 0.14
    diffuse = fft_bandpass(diffuse, 42.0, bright, order=1.8)
    ir += diffuse
    ir /= max(1e-6, float(np.sqrt(np.sum(ir * ir))))
    n_out = x.size + ir_len - 1
    n_fft = 1 << (n_out - 1).bit_length()
    conv = np.fft.irfft(np.fft.rfft(x, n=n_fft) * np.fft.rfft(ir, n=n_fft), n=n_fft)[:x.size]
    return x * (1.0 - wet * 0.42) + conv * wet


def add_modal_burst(
    buf: np.ndarray,
    start_s: float,
    modes: list[tuple[float, float, float]],
    rng: np.random.Generator | None = None,
    attack_s: float = 0.0012,
    pitch_chirp: float = 0.025,
) -> None:
    """Add exponentially damped physical modal resonances (bronze, plastoid, stone, steel)."""
    i0 = int(start_s * SR)
    if i0 >= buf.size:
        return
    rem = buf.size - i0
    t = np.arange(rem, dtype=np.float64) / SR
    acc = np.zeros(rem, dtype=np.float64)
    atk = np.minimum(1.0, t / max(1e-4, attack_s))
    for f, amp, decay in modes:
        ph0 = float(rng.uniform(0.0, 2.0 * math.pi)) if rng is not None else 0.0
        f_inst = f * (1.0 + pitch_chirp * np.exp(-t * 145.0))
        phase = ph0 + 2.0 * math.pi * np.cumsum(f_inst) / SR
        acc += amp * np.sin(phase) * np.exp(-t * decay) * atk
    buf[i0:] += acc


def steel_click(
    n: int,
    t: np.ndarray,
    t0: float,
    rng: np.random.Generator,
    body_hz: float = 460.0,
    weight: float = 1.0,
    dry_decay: float = 145.0,
) -> np.ndarray:
    """Dry machined titanium/steel latch click (tight mechanical transient, zero musical chime)."""
    dt = np.maximum(0.0, t - t0)
    g = (t >= t0).astype(np.float64)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)
    crisp = fft_bandpass(wn, 700.0, 2500.0, order=1.8) * np.exp(-dt * dry_decay) * np.minimum(1.0, dt / 0.0004) * g
    body = fft_bandpass(pn, 140.0, 920.0, order=2.0) * np.exp(-dt * (dry_decay * 0.72)) * np.minimum(1.0, dt / 0.0007) * g
    snap = (
        0.55 * np.sin(2.0 * math.pi * body_hz * dt) * np.exp(-dt * (dry_decay * 1.15))
        + 0.34 * np.sin(2.0 * math.pi * (body_hz * 2.31) * dt + 0.6) * np.exp(-dt * (dry_decay * 1.48))
        + 0.20 * np.sin(2.0 * math.pi * (body_hz * 3.67) * dt + 1.8) * np.exp(-dt * (dry_decay * 1.88))
    ) * np.minimum(1.0, dt / 0.0004) * g
    return soft_clip((crisp * 0.85 + body * 0.92 + snap * 0.42) * weight, 1.32)


def coherent_dispersive_zip(
    n: int,
    alpha: float,
    delay_ms: float,
    lo_hz: float = 280.0,
    hi_hz: float = 2400.0,
    phase_offset: float = 0.0,
) -> np.ndarray:
    """Short phase-dispersive Star Wars plasma-bolt/ricochet zip (zero shrill upper spike)."""
    n_fft = 1
    while n_fft < n + int(SR * 0.22):
        n_fft <<= 1
    f = np.fft.rfftfreq(n_fft, 1.0 / SR)
    t0 = delay_ms / 1000.0
    phi = -2.0 * math.pi * (t0 * f + alpha * np.sqrt(np.maximum(f, 1.0))) + phase_offset
    hp = 1.0 / np.sqrt(1.0 + (lo_hz / np.maximum(f, 1.0)) ** 6.0)
    lp = 1.0 / np.sqrt(1.0 + (f / hi_hz) ** 6.0)
    spec = (hp * lp) * np.exp(1j * phi)
    y = np.fft.irfft(spec, n=n_fft)[:n]
    pk = float(np.max(np.abs(y)))
    return y / pk if pk > 1e-9 else y


def equal_power_loop_xfade(x: np.ndarray, xfade_samples: int) -> np.ndarray:
    """Wrap tail onto head with equal-power sin/cos crossfade (constant RMS for noise textures)."""
    xf = min(xfade_samples, x.size // 3)
    if xf < 4:
        return x
    body = x[:-xf].copy()
    tail = x[-xf:]
    theta = np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float64)
    body[:xf] = body[:xf] * np.sin(theta) + tail * np.cos(theta)
    return body


def align_loop_zero_crossing(x: np.ndarray) -> np.ndarray:
    """Circularly roll a seamless periodic loop so index 0 sits at a clean positive-slope zero crossing."""
    if x.size < 16:
        return x
    # Find all upward zero crossings: x[i-1] <= 0 and x[i] > 0
    prev = np.roll(x, 1)
    crossings = np.flatnonzero((prev <= 0.0) & (x > 0.0))
    if crossings.size == 0:
        return x
    # Choose the crossing with minimum absolute amplitude at the seam
    best = int(crossings[int(np.argmin(np.abs(x[crossings]) + np.abs(prev[crossings])))])
    return np.roll(x, -best)


def fade_edges(x: np.ndarray, fi_ms: float = 2.0, fo_ms: float = 18.0) -> np.ndarray:
    """Smooth raised-cosine fade-in / fade-out so one-shots start and end cleanly at zero."""
    out = x.copy()
    fi = min(int(SR * fi_ms / 1000.0), out.size // 4)
    fo = min(int(SR * fo_ms / 1000.0), out.size // 3)
    if fi > 1:
        out[:fi] *= 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, fi)))
    if fo > 1:
        out[-fo:] *= 0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, fo)))
    return out


def _spectral_telemetry(x: np.ndarray) -> tuple[float, float, float]:
    """Return (spectral_centroid_hz, pct_above_340hz, pct_above_3500hz)."""
    spec = np.abs(np.fft.rfft(x)) ** 2
    freqs = np.fft.rfftfreq(x.size, 1.0 / SR)
    total = float(np.sum(spec)) + 1e-18
    centroid = float(np.sum(freqs * spec) / total)
    pct_340 = 100.0 * float(np.sum(spec[freqs > 340.0]) / total)
    pct_3500 = 100.0 * float(np.sum(spec[freqs > 3500.0]) / total)
    return centroid, pct_340, pct_3500


def write_wav(name: str, samples: np.ndarray, peak_db: float = -1.6, is_loop: bool = False) -> Path:
    """Write DC-removed 44.1 kHz 16-bit mono PCM WAV with telemetry."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0:
        raise ValueError(f"Empty sample buffer for {name}")
    x = x - float(np.mean(x))
    if is_loop:
        x = align_loop_zero_crossing(x)
    peak = float(np.max(np.abs(x)))
    if peak > 1e-8:
        target = 10.0 ** (peak_db / 20.0)
        x = x * (target / peak)
    x = np.clip(x, -0.995, 0.995)
    pcm = np.round(x * 32767.0).astype("<i2")
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    rms_db = 20.0 * math.log10(max(1e-7, float(np.sqrt(np.mean(x * x)))))
    centroid, pct_340, pct_3500 = _spectral_telemetry(x)
    loop_note = ""
    if is_loop:
        seam_jump = abs(float(x[0]) - float(x[-1]))
        avg_step = float(np.mean(np.abs(np.diff(x)))) + 1e-9
        loop_note = f" | seam={seam_jump / avg_step:.2f}x"
    print(
        f"[v2.0.0 SFX] {path.name:28s} | {x.size / SR:4.2f}s | pk={peak_db:+5.1f} dB | "
        f"rms={rms_db:+5.1f} dB | fc={centroid:6.0f} Hz | >340Hz={pct_340:4.1f}% | >3.5kHz={pct_3500:4.2f}%{loop_note}"
    )
    return path


# ==============================================================================
# 1-4. SYNAPSE TELEKINESIS & FORCE SUB-BASS (28-340 Hz, ZERO SHRILL HIGHS)
# ==============================================================================

def gen_force_tk_lock() -> Path:
    """0.095 s: damped 58->36 Hz magnetic sub-thump + low 140 Hz vacuum pull click."""
    dur = 0.095
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200101)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Damped 58 -> 36 Hz magnetic sub-thump (tactile chest pulse)
    f_sub = 36.0 + 22.0 * np.exp(-t * 46.0)
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    sub_env = np.minimum(1.0, t / 0.0028) * np.exp(-t * 25.0)
    sub = (0.86 * np.sin(ph_sub) + 0.20 * np.sin(ph_sub * 2.0)) * sub_env

    # 2. Low 140 Hz vacuum pull click (inward gravitic latch at t=2..22 ms)
    f_vac = 108.0 + 52.0 * np.clip(t / 0.018, 0.0, 1.0)
    ph_vac = 2.0 * math.pi * np.cumsum(f_vac) / SR
    vac_env = np.exp(-((t - 0.011) / 0.0062) ** 2)
    vac_tone = np.sin(ph_vac) * vac_env * 0.68
    vac_air = fft_bandpass(pn, 100.0, 265.0, order=2.6) * vac_env * 0.56

    # 3. Tight damped 140 Hz magnetic lock cavity resonance
    latch = np.zeros(n, dtype=np.float64)
    add_modal_burst(latch, 0.006, [
        (140.0, 0.72, 58.0),
        (228.0, 0.24, 88.0),
    ], rng, attack_s=0.0012, pitch_chirp=0.015)

    # 4. Warm sub-pressure settle cushion
    cushion = fft_bandpass(bn, 28.0, 120.0, order=2.6) * np.minimum(1.0, t / 0.004) * np.exp(-t * 28.0) * 0.34

    mix = soft_clip(sub * 1.06 + vac_tone + vac_air + latch * 0.85 + cushion, 1.24)
    mix = fft_bandpass(mix, 24.0, 315.0, order=3.4)
    return write_wav("force_tk_lock", fade_edges(mix, 1.5, 14.0), peak_db=-3.0)


def gen_force_crush_build_loop() -> Path:
    """Seamless 2.20 s loop: 28/42/64 Hz phase-beating telekinetic sub-pressure + <=300 Hz structural groan."""
    loop_dur = 2.20
    n_loop = int(round(SR * loop_dur))
    xfade_n = int(SR * 0.45)
    n_tex = n_loop + xfade_n
    t_loop = np.arange(n_loop, dtype=np.float64) / SR
    t_tex = np.arange(n_tex, dtype=np.float64) / SR
    rng = np.random.default_rng(200102)

    # 1. Exact-integer-cycle phase-beating telekinetic sub-pressure (28 / 42 / 64 Hz)
    def cyc(target_hz: float) -> float:
        return round(target_hz * loop_dur) / loop_dur

    f28a, f28b = cyc(28.0), cyc(28.91)   # 62 & 64 cycles -> 0.91 Hz slow chest pressure beat
    f42a, f42b = cyc(41.82), cyc(43.18)  # 92 & 95 cycles -> 1.36 Hz gravitic tension beat
    f64a, f64b = cyc(64.09), cyc(65.00)  # 141 & 143 cycles -> upper-sub tactile definition
    f_lfo1 = cyc(0.909)                  # 2 cycles
    f_lfo2 = cyc(1.364)                  # 3 cycles

    sub = (
        0.66 * np.sin(2.0 * math.pi * f28a * t_loop)
        + 0.34 * np.sin(2.0 * math.pi * f28b * t_loop + 0.7)
        + 0.48 * np.sin(2.0 * math.pi * f42a * t_loop + 1.3)
        + 0.24 * np.sin(2.0 * math.pi * f42b * t_loop + 2.1)
        + 0.24 * np.sin(2.0 * math.pi * f64a * t_loop + 0.4)
        + 0.12 * np.sin(2.0 * math.pi * f64b * t_loop + 1.9)
    )
    breath = 0.84 + 0.10 * np.sin(2.0 * math.pi * f_lfo1 * t_loop) + 0.06 * np.cos(2.0 * math.pi * f_lfo2 * t_loop)
    sub = soft_clip(sub * breath, 1.18)

    # 2. Filtered low structural groan (<= 300 Hz): deep gravitic eddy + muffled plastoid/stone strain
    bn = brown_noise(n_tex, rng)
    pn = pink_noise(n_tex, rng)
    groan_f1 = 112.0 + 28.0 * np.sin(2.0 * math.pi * (1.0 / loop_dur) * t_tex + 0.4)
    groan_f2 = 198.0 + 42.0 * np.cos(2.0 * math.pi * (2.0 / loop_dur) * t_tex + 1.2)
    eddy1 = time_varying_bandpass(bn, groan_f1, q=2.5) * 0.62
    eddy2 = time_varying_bandpass(pn, groan_f2, q=3.0) * 0.34
    sub_rumble = fft_bandpass(bn, 26.0, 96.0, order=2.6) * 0.50

    # Organic muffled stress-groan swells (plastoid/stone compressing under telekinetic grip)
    creak = np.zeros(n_tex, dtype=np.float64)
    for ct in (0.28, 0.76, 1.24, 1.72, 2.14, 2.48):
        i0 = int(ct * SR)
        clen = int(SR * rng.uniform(0.14, 0.24))
        if i0 + clen >= n_tex:
            continue
        tc = np.arange(clen, dtype=np.float64) / SR
        uc = tc / (clen / SR)
        f_cr = float(rng.uniform(135.0, 215.0)) * (1.0 + 0.18 * np.sin(2.0 * math.pi * 6.5 * tc))
        ph_cr = 2.0 * math.pi * np.cumsum(f_cr) / SR
        c_env = (np.sin(math.pi * uc) ** 1.6) * float(rng.uniform(0.12, 0.24))
        creak[i0:i0 + clen] += (np.sin(ph_cr) * 0.55 + 0.45 * np.sin(ph_cr * 1.48)) * c_env
    creak = fft_bandpass(creak, 75.0, 275.0, order=2.8)

    tex_loop = equal_power_loop_xfade(eddy1 * 1.18 + eddy2 * 1.32 + sub_rumble + creak * 1.35, xfade_n)
    mix = sub * 0.86 + tex_loop * 0.68
    # Circular zero-phase filtering preserves mathematically seamless loop endpoints
    mix = fft_bandpass(mix, 24.0, 290.0, order=3.4, circular=True)
    return write_wav("force_crush_build_loop", mix, peak_db=-4.2, is_loop=True)


def gen_force_whip_throw() -> Path:
    """0.32 s: 95->34 Hz sub-bass compression tear + low air-pressure boom (<= 340 Hz)."""
    dur = 0.32
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200103)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Brief 18 ms pre-release gravitic compression suck
    u_pre = np.clip(t / 0.020, 0.0, 1.0)
    pre_env = (u_pre ** 1.3) * np.exp(-np.maximum(0.0, t - 0.017) * 180.0) * (t < 0.028)
    pre_suck = fft_bandpass(pn, 72.0, 240.0, order=2.5) * pre_env * 0.55

    # 2. Ferocious 95 -> 34 Hz sub-bass compression tear at t = 0.016 s
    ct = np.maximum(0.0, t - 0.016)
    cg = (t >= 0.015).astype(np.float64)
    f_whip = 34.0 + 61.0 * np.exp(-ct * 17.5)
    ph_whip = 2.0 * math.pi * np.cumsum(f_whip) / SR
    sub_env = np.minimum(1.0, ct / 0.0032) * np.exp(-ct * 8.2) * cg
    sub = soft_clip(
        (0.84 * np.sin(ph_whip) + 0.28 * np.sin(ph_whip * 1.99) + 0.10 * np.sin(ph_whip * 2.96)) * sub_env,
        1.45,
        asym=0.03,
    )

    # 3. Low Doppler air-pressure boom sweeping 315 -> 58 Hz (strictly <= 340 Hz!)
    sweep_f = 58.0 + 258.0 * np.exp(-ct * 11.5)
    air_tear = time_varying_bandpass(pn, sweep_f, q=1.45) * np.minimum(1.0, ct / 0.005) * np.exp(-ct * 9.5) * cg
    boom_rumble = fft_bandpass(bn, 26.0, 155.0, order=2.6) * np.minimum(1.0, ct / 0.008) * np.exp(-ct * 6.8) * cg

    mix = pre_suck + sub * 1.22 + air_tear * 0.72 + boom_rumble * 0.68
    mix = soft_clip(mix, 1.20)
    mix = temple_reverb(mix, rt60=0.42, wet=0.14, predelay_ms=10.0, bright=320.0, seed=200103)
    mix = fft_bandpass(mix, 24.0, 330.0, order=3.4)
    return write_wav("force_whip_throw", fade_edges(mix, 2.0, 26.0), peak_db=-2.2)


def gen_force_wall_splat() -> Path:
    """0.42 s: seismic 48 Hz body-into-marble sub-thud + dense stone/plastoid composite crunch."""
    dur = 0.42
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200104)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Seismic 48 Hz body-into-marble sub-thud (92 -> 44 Hz fast drop anchored near 48 Hz)
    f_sub = 44.0 + 48.0 * np.exp(-t * 28.0)
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    sub_env = np.minimum(1.0, t / 0.0022) * np.exp(-t * 9.6)
    sub_thud = soft_clip((0.88 * np.sin(ph_sub) + 0.30 * np.sin(ph_sub * 2.01)) * sub_env, 1.65, asym=0.05)

    # 2. Dense marble-wall structural impact slap + low seismic rumble
    wall_slap = fft_bandpass(pn, 130.0, 1180.0, order=2.0) * np.minimum(1.0, t / 0.001) * np.exp(-t * 28.0) * 1.35
    marble_rumble = fft_bandpass(bn, 30.0, 195.0, order=2.4) * np.minimum(1.0, t / 0.006) * np.exp(-t * 10.5) * 0.65

    # 3. Heavy plastoid armor composite crunch + secondary buckle (+26 ms & +62 ms)
    imp = wn * np.exp(-t * 72.0)
    imp[:int(SR * 0.008)] *= 2.8
    plastoid = resonant_bank(
        imp,
        [245.0, 480.0, 910.0, 1490.0, 2120.0],
        [4.0, 4.8, 5.8, 5.2, 4.2],
        [1.15, 1.15, 1.35, 1.05, 0.55],
    ) * np.exp(-t * 15.0)
    crunch_snap = fft_bandpass(wn, 420.0, 2350.0, order=2.0) * np.minimum(1.0, t / 0.0007) * np.exp(-t * 58.0) * 1.25

    buckle = np.zeros(n, dtype=np.float64)
    add_modal_burst(buckle, 0.025, [(320.0, 0.55, 38.0), (710.0, 0.44, 52.0), (1380.0, 0.28, 72.0)], rng)
    add_modal_burst(buckle, 0.064, [(265.0, 0.34, 48.0), (610.0, 0.26, 65.0), (1180.0, 0.16, 86.0)], rng)

    # 4. Falling marble chips & masonry grit scatter (0.04..0.30 s)
    grit = np.zeros(n, dtype=np.float64)
    for dt_hit in (0.042, 0.078, 0.115, 0.158, 0.205, 0.258):
        i0 = int(dt_hit * SR)
        glen = int(SR * rng.uniform(0.010, 0.024))
        if i0 + glen >= n:
            continue
        tg = np.arange(glen, dtype=np.float64) / SR
        fc = float(rng.uniform(460.0, 1780.0))
        amp = float(rng.uniform(0.22, 0.42)) * math.exp(-dt_hit * 3.8)
        chip = (0.45 * np.sin(2.0 * math.pi * fc * tg) + 0.55 * pn[i0:i0 + glen]) * np.exp(-tg * 115.0)
        grit[i0:i0 + glen] += chip * amp
    grit = fft_bandpass(grit, 300.0, 2250.0, order=2.2)

    mix = soft_clip(
        sub_thud * 1.02 + wall_slap * 0.95 + marble_rumble + plastoid * 1.15 + crunch_snap * 0.82 + buckle * 0.82 + grit * 0.78,
        1.32,
    )
    mix = temple_reverb(mix, rt60=0.52, wet=0.18, predelay_ms=10.0, bright=1750.0, seed=200104)
    mix = fft_bandpass(mix, 26.0, 2650.0, order=2.8)
    return write_wav("force_wall_splat", fade_edges(mix, 1.5, 28.0), peak_db=-1.4)


# ==============================================================================
# 5-10. JEDI: FALLEN ORDER MELEE DUELING & PRECISION EVASION
# ==============================================================================

def gen_saber_parry_golden() -> Path:
    """0.46 s: warm bronze/titanium bell-clang (480/890/1420/2080 Hz) + 65 Hz chest punch + subtle Kyber bloom."""
    dur = 0.46
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200201)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. 65 Hz chest punch (grounded kinetic deflection weight)
    f_punch = 60.0 + 54.0 * np.exp(-t * 34.0)
    ph_punch = 2.0 * math.pi * np.cumsum(f_punch) / SR
    punch = soft_clip(
        (0.88 * np.sin(ph_punch) + 0.24 * np.sin(ph_punch * 2.0)) * np.minimum(1.0, t / 0.0014) * np.exp(-t * 20.5),
        1.42,
    )

    # 2. Warm bronze/titanium bell-clang (480 / 890 / 1420 / 2080 Hz damped partials, ZERO >2.8 kHz screech)
    bell = np.zeros(n, dtype=np.float64)
    add_modal_burst(bell, 0.0008, [
        (240.0, 0.34, 11.5),
        (480.0, 0.74, 8.2),
        (484.2, 0.24, 9.8),
        (890.0, 0.62, 10.2),
        (896.5, 0.20, 12.0),
        (1420.0, 0.44, 14.0),
        (1428.5, 0.15, 16.5),
        (2080.0, 0.24, 21.5),
    ], rng, attack_s=0.0008, pitch_chirp=0.018)

    # 3. Crisp saber-plasma deflection flash crackle at impact (0..38 ms)
    arc_flash = fft_bandpass(wn, 340.0, 2350.0, order=2.2) * np.minimum(1.0, t / 0.0005) * np.exp(-t * 68.0) * 0.85
    plasma_bite = fft_bandpass(pn, 180.0, 1150.0, order=2.0) * np.minimum(1.0, t / 0.001) * np.exp(-t * 32.0) * 0.60

    # 4. Subtle noble Kyber harmonic bloom (warm open fifth shimmer swelling 25..240 ms)
    bloom_env = np.minimum(1.0, np.maximum(0.0, t - 0.010) / 0.042) * np.exp(-np.maximum(0.0, t - 0.048) * 6.8) * (t >= 0.010)
    shimmer_lfo = 0.88 + 0.12 * np.sin(2.0 * math.pi * 14.5 * t)
    kyber_bloom = (
        0.42 * np.sin(2.0 * math.pi * 720.0 * t + 0.2)
        + 0.34 * np.sin(2.0 * math.pi * 1080.0 * t + 0.9)
        + 0.18 * np.sin(2.0 * math.pi * 1440.0 * t + 1.7)
        + 0.14 * np.sin(2.0 * math.pi * 724.5 * t + 2.3)
    ) * bloom_env * shimmer_lfo * 0.42

    mix = soft_clip(punch * 1.05 + bell * 0.96 + arc_flash * 0.72 + plasma_bite + kyber_bloom, 1.22)
    mix = temple_reverb(mix, rt60=0.56, wet=0.18, predelay_ms=9.0, bright=2100.0, seed=200201)
    mix = fft_bandpass(mix, 36.0, 2600.0, order=3.4)
    return write_wav("saber_parry_golden", fade_edges(mix, 0.8, 32.0), peak_db=-1.4)


def gen_saber_guard_break() -> Path:
    """0.52 s: overloaded plasma discharge drop + deep 42 Hz sub-collapse + metallic buckle crack."""
    dur = 0.52
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200202)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Deep 42 Hz seismic stance sub-collapse (175 -> 40 Hz drop)
    f_sub = 40.0 + 135.0 * np.exp(-t * 11.8)
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    sub_env = np.minimum(1.0, t / 0.0022) * np.exp(-t * 4.9)
    sub_collapse = soft_clip(
        (0.86 * np.sin(ph_sub) + 0.32 * np.sin(ph_sub * 1.98) + 0.14 * np.sin(ph_sub * 2.95)) * sub_env,
        1.68,
        asym=0.05,
    )

    # 2. Overloaded plasma containment discharge drop (310 -> 74 Hz sputtering buzz)
    f_dis = 74.0 + 236.0 * np.exp(-t * 7.5)
    sputter = 1.0 + 0.32 * np.sin(2.0 * math.pi * (58.0 - 22.0 * t) * t)
    ph_dis = 2.0 * math.pi * np.cumsum(f_dis) / SR
    plasma_raw = (
        0.58 * np.sin(ph_dis)
        + 0.42 * np.sin(2.0 * ph_dis + 0.4)
        + 0.30 * np.sin(3.0 * ph_dis + 1.1)
        + 0.20 * np.sin(4.0 * ph_dis + 1.8)
        + 0.12 * np.sin(5.0 * ph_dis)
    )
    plasma_drop = soft_clip(plasma_raw * sputter, 1.9) * np.minimum(1.0, t / 0.002) * np.exp(-t * 6.4)
    plasma_drop = fft_bandpass(plasma_drop, 110.0, 1950.0, order=2.4)

    # 3. Metallic buckle / arc-capacitor shatter crack (t=0.001 s & +30 ms)
    buckle = steel_click(n, t, 0.001, rng, body_hz=510.0, weight=1.35, dry_decay=95.0)
    buckle += steel_click(n, t, 0.030, rng, body_hz=350.0, weight=1.12, dry_decay=86.0)
    shatter_modes = np.zeros(n, dtype=np.float64)
    add_modal_burst(shatter_modes, 0.002, [
        (520.0, 0.62, 22.0),
        (930.0, 0.56, 26.0),
        (1560.0, 0.44, 34.0),
        (2140.0, 0.28, 44.0),
    ], rng, attack_s=0.0008, pitch_chirp=0.035)
    arc_burst = fft_bandpass(wn, 380.0, 2450.0, order=2.0) * np.minimum(1.0, t / 0.0007) * np.exp(-t * 38.0) * 1.05
    low_tail = fft_bandpass(bn, 32.0, 185.0, order=2.4) * np.minimum(1.0, t / 0.010) * np.exp(-t * 5.2) * 0.54

    mix = soft_clip(
        sub_collapse * 1.02 + plasma_drop * 0.88 + buckle * 0.96 + shatter_modes * 0.92 + arc_burst * 0.82 + low_tail,
        1.28,
    )
    mix = temple_reverb(mix, rt60=0.58, wet=0.18, predelay_ms=11.0, bright=1950.0, seed=200202)
    mix = fft_bandpass(mix, 28.0, 2600.0, order=3.0)
    return write_wav("saber_guard_break", fade_edges(mix, 1.2, 34.0), peak_db=-1.4)


def gen_saber_unblockable_warn() -> Path:
    """0.56 s: ominous Fallen Order low crimson-surge horn/sub-bass swell (55->115->48 Hz + dark growl <= 480 Hz)."""
    dur = 0.56
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200203)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Pitch trajectory: ominous surge 55 -> 115 Hz (0..0.165 s), then menacing drop 115 -> 48 Hz (0.165..0.52 s)
    t_peak = 0.165
    u_rise = np.clip(t / t_peak, 0.0, 1.0)
    dt_fall = np.maximum(0.0, t - t_peak)
    f_curve = np.where(
        t < t_peak,
        55.0 + 60.0 * (np.sin(0.5 * math.pi * u_rise) ** 1.25),
        48.0 + 67.0 * np.exp(-((dt_fall / 0.135) ** 1.25)),
    )
    # Subtle dark-side brass pitch quiver
    f_curve *= 1.0 + 0.008 * np.sin(2.0 * math.pi * 24.0 * t)
    ph1 = 2.0 * math.pi * np.cumsum(f_curve) / SR
    ph2 = 2.0 * math.pi * np.cumsum(f_curve * 1.011) / SR
    ph_sub = 2.0 * math.pi * np.cumsum(np.maximum(28.0, f_curve * 0.5)) / SR

    # Double-pulse crimson threat cadence (quick alert swell at 0.04 s -> dramatic crest at 0.165 s -> ominous tail)
    env_main = (
        np.minimum(1.0, t / 0.028)
        * (0.72 + 0.34 * np.exp(-((t - 0.045) / 0.032) ** 2) + 0.45 * np.exp(-((t - 0.165) / 0.055) ** 2))
        * np.exp(-np.maximum(0.0, t - 0.21) * 5.2)
    )
    # Dark crimson horn harmonics (kept warm & ominous <= 480 Hz)
    horn = (
        0.70 * np.sin(ph1)
        + 0.46 * np.sin(ph2 + 0.5)
        + 0.38 * np.sin(ph_sub)
        + 0.54 * np.sin(2.0 * ph1 + 0.3)
        + 0.36 * np.sin(3.0 * ph1 + 0.9)
        + 0.22 * np.sin(4.0 * ph1 + 1.4)
    ) * env_main
    horn = soft_clip(horn, 1.58, asym=0.04)

    # 2. Dark resonant growl (sweeping 180 -> 415 -> 150 Hz, modulated by 28 Hz menacing flutter)
    growl_f = np.where(
        t < t_peak,
        180.0 + 235.0 * u_rise,
        150.0 + 265.0 * np.exp(-dt_fall * 7.2),
    )
    growl_mod = 0.76 + 0.24 * np.sin(2.0 * math.pi * 28.0 * t)
    growl = time_varying_bandpass(pn, growl_f, q=2.5) * env_main * growl_mod * 0.85

    # 3. Subterranean dark-side air undertow
    undertow = fft_bandpass(bn, 28.0, 170.0, order=2.6) * env_main * 0.50

    mix = soft_clip(horn * 0.96 + growl + undertow, 1.24)
    mix = temple_reverb(mix, rt60=0.52, wet=0.16, predelay_ms=11.0, bright=460.0, seed=200203)
    mix = fft_bandpass(mix, 26.0, 470.0, order=3.4)
    return write_wav("saber_unblockable_warn", fade_edges(mix, 4.0, 36.0), peak_db=-2.2)


def gen_force_precision_evade() -> Path:
    """0.34 s: silky sub-bass time-slip pressure drop (110->38 Hz) + airy low-passed Force whoosh (<= 650 Hz)."""
    dur = 0.34
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    u = t / dur
    rng = np.random.default_rng(200204)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Silky sub-bass time-slip drop (110 -> 38 Hz, liquid clean fundamental!)
    f_slip = 38.0 + 72.0 * np.exp(-t * 11.2)
    ph_slip = 2.0 * math.pi * np.cumsum(f_slip) / SR
    slip_env = np.minimum(1.0, t / 0.008) * np.exp(-t * 5.0)
    sub_slip = (0.88 * np.sin(ph_slip) + 0.18 * np.sin(ph_slip * 1.50) + 0.14 * np.sin(ph_slip * 2.0)) * slip_env

    # 2. Airy low-passed Force whoosh sweeping 560 -> 130 Hz (<= 650 Hz)
    whoosh_arc = (np.sin(math.pi * np.clip(u / 0.92, 0.0, 1.0)) ** 1.15) * (u <= 0.92)
    whoosh_f = 130.0 + 430.0 * np.exp(-t * 8.5)
    whoosh_air = time_varying_bandpass(pn, whoosh_f, q=1.60) * whoosh_arc * 0.98
    whoosh_low = fft_bandpass(bn, 32.0, 190.0, order=2.6) * whoosh_arc * 0.56

    # 3. Soft wool-cloak slip micro-sweep (240..580 Hz)
    cloak = fft_bandpass(pn, 240.0, 580.0, order=2.4) * np.exp(-((t - 0.085) / 0.042) ** 2) * 0.42

    mix = soft_clip(sub_slip * 1.08 + whoosh_air * 0.85 + whoosh_low + cloak, 1.16)
    mix = temple_reverb(mix, rt60=0.40, wet=0.14, predelay_ms=10.0, bright=580.0, seed=200204)
    mix = fft_bandpass(mix, 26.0, 620.0, order=3.4)
    return write_wav("force_precision_evade", fade_edges(mix, 3.0, 28.0), peak_db=-2.4)


def gen_saber_whoosh_loop() -> Path:
    """Seamless 1.60 s loop: continuous smooth plasma air-shear hum/whoosh (110..620 Hz resonant plasma chorus)."""
    loop_dur = 1.60
    n_loop = int(round(SR * loop_dur))
    xfade_n = int(SR * 0.40)
    n_tex = n_loop + xfade_n
    t_loop = np.arange(n_loop, dtype=np.float64) / SR
    t_tex = np.arange(n_tex, dtype=np.float64) / SR
    rng = np.random.default_rng(200205)

    def cyc(target_hz: float) -> float:
        return round(target_hz * loop_dur) / loop_dur

    # 1. Exact-integer-cycle resonant plasma chorus (110..620 Hz)
    f0a, f0b = cyc(112.5), cyc(114.375)   # warm 1.875 Hz Ben Burtt dual-oscillator beat
    f_fifth = cyc(168.75)
    f2a, f2b = cyc(225.0), cyc(228.125)
    f3a, f3b = cyc(337.5), cyc(341.25)
    f4 = cyc(450.0)
    f5 = cyc(562.5)
    f_lfo = cyc(1.25)  # 2 cycles / 1.6 s gentle plasma swirl

    swirl = 0.86 + 0.14 * np.sin(2.0 * math.pi * f_lfo * t_loop)
    plasma = (
        0.54 * np.sin(2.0 * math.pi * f0a * t_loop)
        + 0.42 * np.sin(2.0 * math.pi * f0b * t_loop + 0.6)
        + 0.24 * np.sin(2.0 * math.pi * f_fifth * t_loop + 1.1)
        + 0.36 * np.sin(2.0 * math.pi * f2a * t_loop + 0.3)
        + 0.26 * np.sin(2.0 * math.pi * f2b * t_loop + 1.7)
        + 0.22 * np.sin(2.0 * math.pi * f3a * t_loop + 0.8)
        + 0.14 * np.sin(2.0 * math.pi * f3b * t_loop + 2.2)
        + 0.14 * np.sin(2.0 * math.pi * f4 * t_loop + 1.4)
        + 0.08 * np.sin(2.0 * math.pi * f5 * t_loop + 0.5)
    ) * swirl
    plasma = soft_clip(plasma, 1.32)

    # 2. Smooth continuous plasma air-shear whoosh texture (equal-power crossfaded)
    pn = pink_noise(n_tex, rng)
    bn = brown_noise(n_tex, rng)
    shear_f1 = 245.0 + 75.0 * np.sin(2.0 * math.pi * f_lfo * t_tex + 0.5)
    shear_f2 = 455.0 + 95.0 * np.cos(2.0 * math.pi * (f_lfo * 1.5) * t_tex + 1.3)
    shear = (
        time_varying_bandpass(pn, shear_f1, q=1.55) * 0.68
        + time_varying_bandpass(pn, shear_f2, q=1.85) * 0.46
        + fft_bandpass(bn, 95.0, 260.0, order=2.4) * 0.42
    )
    shear_loop = equal_power_loop_xfade(shear, xfade_n)

    mix = plasma * 0.74 + shear_loop * 0.62
    mix = fft_bandpass(mix, 88.0, 635.0, order=3.0, circular=True)
    return write_wav("saber_whoosh_loop", mix, peak_db=-3.0, is_loop=True)


def gen_saber_ground_stab() -> Path:
    """0.40 s: 68 Hz seismic plunge impact + hot plasma-into-stone fissure hiss (low-passed <= 2.4 kHz)."""
    dur = 0.40
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200206)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. 68 Hz seismic blade-plunge impact (132 -> 56 Hz anchored around 68 Hz)
    f_sub = 56.0 + 76.0 * np.exp(-t * 32.0)
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    sub_env = np.minimum(1.0, t / 0.0016) * np.exp(-t * 12.8)
    seismic = soft_clip((0.88 * np.sin(ph_sub) + 0.28 * np.sin(ph_sub * 2.0)) * sub_env, 1.55, asym=0.04)

    # 2. Stone-fissure penetration crack (0..55 ms)
    crack = fft_bandpass(wn, 200.0, 1750.0, order=2.2) * np.minimum(1.0, t / 0.0007) * np.exp(-t * 48.0) * 1.05
    fissure = np.zeros(n, dtype=np.float64)
    add_modal_burst(fissure, 0.002, [(195.0, 0.50, 38.0), (440.0, 0.36, 54.0), (960.0, 0.22, 76.0)], rng)
    add_modal_burst(fissure, 0.022, [(280.0, 0.28, 48.0), (740.0, 0.18, 68.0)], rng)

    # 3. Hot plasma-into-stone molten fissure hiss (<= 2.4 kHz)
    ts = np.maximum(0.0, t - 0.008)
    sg = (t >= 0.008).astype(np.float64)
    hiss_lfo = 0.72 + 0.28 * np.tanh(fft_bandpass(rng.standard_normal(n), 6.0, 34.0, order=2.0) * 1.8)
    hiss_f = 1850.0 * np.exp(-ts * 3.8) + 640.0
    hiss = time_varying_bandpass(pn, hiss_f, q=0.95) * hiss_lfo * np.minimum(1.0, ts / 0.008) * np.exp(-ts * 5.6) * sg * 0.96

    # Embedded overloaded saber-core hum biting into marble (118 / 236 Hz)
    core_hum = (
        0.52 * np.sin(2.0 * math.pi * 118.0 * t)
        + 0.32 * np.sin(2.0 * math.pi * 236.0 * t + 0.5)
        + 0.16 * np.sin(2.0 * math.pi * 354.0 * t + 1.1)
    ) * np.minimum(1.0, t / 0.004) * np.exp(-t * 7.8) * 0.42

    # Tiny molten stone sputter pops
    sputter = np.zeros(n, dtype=np.float64)
    for pt in rng.uniform(0.022, 0.32, size=18):
        i0 = int(pt * SR)
        plen = int(SR * rng.uniform(0.004, 0.012))
        if i0 + plen >= n:
            continue
        tp = np.arange(plen, dtype=np.float64) / SR
        fc = float(rng.uniform(720.0, 2150.0))
        amp = float(rng.uniform(0.12, 0.30)) * math.exp(-pt * 4.5)
        sputter[i0:i0 + plen] += (0.4 * np.sin(2.0 * math.pi * fc * tp) + 0.6 * pn[i0:i0 + plen]) * np.exp(-tp * 220.0) * amp
    sputter = fft_bandpass(sputter, 520.0, 2250.0, order=2.4)
    rumble = fft_bandpass(bn, 36.0, 200.0, order=2.4) * np.exp(-t * 10.0) * 0.52

    mix = soft_clip(seismic * 1.02 + crack * 0.96 + fissure * 0.75 + hiss * 1.18 + core_hum * 1.05 + sputter * 0.76 + rumble * 0.48, 1.30)
    mix = temple_reverb(mix, rt60=0.46, wet=0.16, predelay_ms=9.0, bright=2050.0, seed=200206)
    mix = fft_bandpass(mix, 32.0, 2350.0, order=3.2)
    return write_wav("saber_ground_stab", fade_edges(mix, 1.2, 26.0), peak_db=-1.4)


# ==============================================================================
# 11-17. THE DIVISION BALLISTICS, SUPPRESSION & TACTICAL FOLEY
# ==============================================================================

def _synth_blaster_whiz(name: str, dur: float, seed: int, pitch_mul: float, cpa_s: float) -> Path:
    """Supersonic plasma snap-crack + Doppler low whoosh (90..2600 Hz)."""
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(seed)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Supersonic plasma N-wave snap-crack right at closest point of approach (cpa_s)
    dt = np.maximum(0.0, t - cpa_s)
    cg = (t >= cpa_s).astype(np.float64)
    snap_crack = fft_bandpass(wn, 340.0, 2450.0 * min(1.04, pitch_mul), order=2.2) * np.minimum(1.0, dt / 0.0004) * np.exp(-dt * 115.0) * cg * 1.15

    # Tight coherent Star Wars plasma zip fused with the shock crack
    zip_sig = coherent_dispersive_zip(
        n,
        alpha=2.55 / math.sqrt(pitch_mul),
        delay_ms=cpa_s * 1000.0 - 4.0,
        lo_hz=260.0 * pitch_mul,
        hi_hz=2350.0 * min(1.05, pitch_mul),
        phase_offset=0.5 if seed % 2 else 1.9,
    )
    zip_env = np.exp(-((t - (cpa_s + 0.010)) / 0.022) ** 2)
    plasma_zip = soft_clip(zip_sig * 1.8, 1.55) * zip_env * 0.78

    # 2. Doppler approach -> recession low air-shear whoosh
    rel_t = (t - cpa_s) / max(0.035, dur * 0.42)
    doppler_ratio = 1.0 / (1.0 + 0.72 * np.tanh(rel_t * 1.65))  # shifts sharply down across CPA
    whoosh_f = np.clip(620.0 * pitch_mul * doppler_ratio, 115.0, 2100.0)
    whoosh_env = np.exp(-((t - (cpa_s + 0.006)) / (dur * 0.30)) ** 2)
    whoosh_mid = time_varying_bandpass(pn, whoosh_f, q=1.55) * whoosh_env * 0.96
    whoosh_low = fft_bandpass(bn, 85.0, 320.0, order=2.4) * whoosh_env * 0.78

    # Subtle Doppler plasma core hum sliding downward as bolt passes ear
    f_hum = np.clip(290.0 * pitch_mul * doppler_ratio, 95.0, 720.0)
    ph_hum = 2.0 * math.pi * np.cumsum(f_hum) / SR
    core_pass = (0.65 * np.sin(ph_hum) + 0.35 * np.sin(2.0 * ph_hum + 0.4)) * whoosh_env * 0.34

    mix = soft_clip(snap_crack + plasma_zip + whoosh_mid * 0.85 + whoosh_low + core_pass, 1.30)
    mix = fft_bandpass(mix, 85.0, 2600.0, order=3.0)
    return write_wav(name, fade_edges(mix, 2.5, 18.0), peak_db=-1.6)


def gen_blaster_whiz_near_1() -> Path:
    """0.16 s: crisp supersonic plasma snap-crack + Doppler low whoosh (90..2600 Hz)."""
    return _synth_blaster_whiz("blaster_whiz_near_1", dur=0.160, seed=200301, pitch_mul=1.04, cpa_s=0.048)


def gen_blaster_whiz_near_2() -> Path:
    """0.17 s: distinct heavier/lower timbre variation of supersonic plasma snap-whiz."""
    return _synth_blaster_whiz("blaster_whiz_near_2", dur=0.170, seed=200302, pitch_mul=0.88, cpa_s=0.056)


def gen_bolt_impact_stone_1() -> Path:
    """0.19 s: granite/marble chip crack + warm plasma sizzle."""
    dur = 0.19
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200303)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Dense granite/marble impact thud (115 -> 56 Hz)
    f_thud = 56.0 + 59.0 * np.exp(-t * 54.0)
    thud = np.sin(2.0 * math.pi * np.cumsum(f_thud) / SR) * np.minimum(1.0, t / 0.0008) * np.exp(-t * 34.0) * 1.05

    # 2. Sharp brittle marble chip crack
    crack = fft_bandpass(wn, 420.0, 2750.0, order=2.0) * np.minimum(1.0, t / 0.0004) * np.exp(-t * 92.0) * 1.15
    stone_body = fft_bandpass(pn, 150.0, 1150.0, order=2.0) * np.minimum(1.0, t / 0.0008) * np.exp(-t * 46.0) * 0.85

    # 3. Warm localized plasma scorch sizzle (0.005..0.18 s)
    sizz_lfo = 0.65 + 0.35 * np.tanh(fft_bandpass(rng.standard_normal(n), 12.0, 48.0, order=2.0) * 1.9)
    sizzle = time_varying_bandpass(pn, 2100.0 * np.exp(-t * 6.5) + 650.0, q=1.1) * sizz_lfo * np.minimum(1.0, t / 0.004) * np.exp(-t * 14.5) * 0.72

    # 4. Tumbling marble spall chips (+20..125 ms)
    chips = np.zeros(n, dtype=np.float64)
    for dt_c in (0.022, 0.048, 0.079, 0.114):
        i0 = int(dt_c * SR)
        clen = int(SR * rng.uniform(0.006, 0.014))
        if i0 + clen >= n:
            continue
        tc = np.arange(clen, dtype=np.float64) / SR
        fc = float(rng.uniform(820.0, 2200.0))
        amp = float(rng.uniform(0.18, 0.36)) * math.exp(-dt_c * 7.5)
        chips[i0:i0 + clen] += (0.45 * np.sin(2.0 * math.pi * fc * tc) + 0.55 * pn[i0:i0 + clen]) * np.exp(-tc * 210.0) * amp
    chips = fft_bandpass(chips, 480.0, 2600.0, order=2.2)
    grit_lo = fft_bandpass(bn, 55.0, 260.0, order=2.2) * np.exp(-t * 28.0) * 0.42

    mix = soft_clip(thud + crack * 0.92 + stone_body * 0.78 + sizzle + chips * 0.68 + grit_lo, 1.32)
    mix = temple_reverb(mix, rt60=0.30, wet=0.14, predelay_ms=7.0, bright=2100.0, seed=200303)
    mix = fft_bandpass(mix, 46.0, 2900.0, order=2.8)
    return write_wav("bolt_impact_stone_1", fade_edges(mix, 0.6, 18.0), peak_db=-1.5)


def gen_bolt_impact_stone_2() -> Path:
    """0.20 s: metallic/stone ricochet impact variation."""
    dur = 0.20
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200304)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Crisp stone/trim impact punch
    f_thud = 62.0 + 72.0 * np.exp(-t * 58.0)
    thud = np.sin(2.0 * math.pi * np.cumsum(f_thud) / SR) * np.minimum(1.0, t / 0.0007) * np.exp(-t * 36.0) * 0.96
    crack = fft_bandpass(wn, 480.0, 2850.0, order=2.0) * np.minimum(1.0, t / 0.0004) * np.exp(-t * 96.0) * 1.05

    # 2. Glancing metallic/stone plasma ricochet deflect (warm damped sweep 1720 -> 580 Hz)
    f_ric = 580.0 + 1140.0 * np.exp(-t * 24.0)
    ph_ric = 2.0 * math.pi * np.cumsum(f_ric) / SR
    ric_env = np.minimum(1.0, np.maximum(0.0, t - 0.004) / 0.004) * np.exp(-np.maximum(0.0, t - 0.004) * 20.0) * (t >= 0.004)
    ricochet = (0.68 * np.sin(ph_ric) + 0.28 * np.sin(ph_ric * 1.49 + 0.5)) * ric_env * 0.68

    # Dispersive metallic-trim glancing ping
    trim = np.zeros(n, dtype=np.float64)
    add_modal_burst(trim, 0.001, [
        (840.0, 0.42, 42.0),
        (1520.0, 0.34, 52.0),
        (2210.0, 0.20, 68.0),
    ], rng, attack_s=0.0006, pitch_chirp=0.022)

    # 3. Brief scorch sizzle + chip settle
    sizzle = fft_bandpass(pn, 520.0, 2350.0, order=2.2) * np.minimum(1.0, t / 0.003) * np.exp(-t * 17.5) * 0.56
    add_modal_burst(trim, 0.044, [(1180.0, 0.16, 120.0), (1890.0, 0.10, 150.0)], rng)

    mix = soft_clip(thud + crack * 0.88 + ricochet + trim * 0.72 + sizzle, 1.30)
    mix = temple_reverb(mix, rt60=0.32, wet=0.14, predelay_ms=7.0, bright=2200.0, seed=200304)
    mix = fft_bandpass(mix, 48.0, 3000.0, order=2.8)
    return write_wav("bolt_impact_stone_2", fade_edges(mix, 0.6, 18.0), peak_db=-1.5)


def gen_armor_plate_break() -> Path:
    """0.34 s: distinct Division-style plastoid composite plate shatter + crisp snap crack + low thump."""
    dur = 0.34
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200305)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Heavy kinetic armor-break chest thump (138 -> 46 Hz)
    f_sub = 46.0 + 92.0 * np.exp(-t * 36.0)
    ph_sub = 2.0 * math.pi * np.cumsum(f_sub) / SR
    thump = soft_clip(
        (0.88 * np.sin(ph_sub) + 0.28 * np.sin(ph_sub * 2.01)) * np.minimum(1.0, t / 0.0012) * np.exp(-t * 17.0),
        1.52,
    )

    # 2. Primary brittle plastoid composite plate snap-fracture
    snap = fft_bandpass(wn, 540.0, 3050.0, order=2.0) * np.minimum(1.0, t / 0.0004) * np.exp(-t * 88.0) * 1.18
    imp = wn * np.exp(-t * 82.0)
    imp[:int(SR * 0.006)] *= 2.5
    plate_split = resonant_bank(
        imp,
        [310.0, 615.0, 1140.0, 1880.0, 2620.0],
        [4.8, 5.6, 6.4, 6.0, 4.6],
        [1.05, 0.96, 1.12, 0.88, 0.45],
    ) * np.exp(-t * 19.0)

    # 3. Division-style cascading shattered ceramic/plastoid plate shards (+16..185 ms)
    shards = np.zeros(n, dtype=np.float64)
    shard_events = [
        (0.016, 1.00, 960.0, 1780.0, 2540.0),
        (0.034, 0.82, 740.0, 1460.0, 2260.0),
        (0.056, 0.68, 1120.0, 1980.0, 2720.0),
        (0.084, 0.52, 680.0, 1340.0, 2120.0),
        (0.118, 0.38, 920.0, 1690.0, 2410.0),
        (0.158, 0.26, 810.0, 1520.0, 2240.0),
    ]
    for st_s, amp, f1, f2, f3 in shard_events:
        add_modal_burst(shards, st_s, [
            (f1, 0.44 * amp, 78.0),
            (f2, 0.38 * amp, 96.0),
            (f3, 0.22 * amp, 125.0),
        ], rng, attack_s=0.0004, pitch_chirp=0.025)
        # Dry composite fracture snap noise accompanying each shard split
        i0 = int(st_s * SR)
        slen = int(SR * 0.012)
        if i0 + slen < n:
            ts = np.arange(slen, dtype=np.float64) / SR
            shards[i0:i0 + slen] += pn[i0:i0 + slen] * np.exp(-ts * 210.0) * 0.26 * amp
    shards = fft_bandpass(shards, 420.0, 3150.0, order=2.4)

    # 4. Short under-armor pressurized seal puff & body drop weight
    seal = fft_bandpass(bn, 55.0, 290.0, order=2.2) * np.minimum(1.0, t / 0.003) * np.exp(-t * 18.0) * 0.40

    mix = soft_clip(thump * 0.92 + snap * 1.22 + plate_split * 1.28 + shards * 1.42 + seal, 1.32)
    mix = temple_reverb(mix, rt60=0.36, wet=0.13, predelay_ms=8.0, bright=2550.0, seed=200305)
    mix = fft_bandpass(mix, 38.0, 3250.0, order=2.8)
    return write_wav("armor_plate_break", fade_edges(mix, 0.6, 22.0), peak_db=-1.4)


def gen_cover_snap_armor() -> Path:
    """0.21 s: clone plastoid shoulder/knee thud against stone + heavy webbing rustle."""
    dur = 0.21
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200306)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)

    # 1. Tactical undersuit / heavy webbing brush-in (0..45 ms)
    slide_env = np.exp(-((t - 0.020) / 0.016) ** 2)
    webbing_in = fft_bandpass(pn, 220.0, 1350.0, order=2.2) * slide_env * 0.56

    # 2. Plastoid shoulder/knee solid thud against marble cover wall (t = 0.024 s)
    t_hit = 0.024
    dt = np.maximum(0.0, t - t_hit)
    hg = (t >= t_hit).astype(np.float64)
    f_thud = 44.0 + 38.0 * np.exp(-dt * 44.0)
    ph_thud = 2.0 * math.pi * np.cumsum(f_thud) / SR
    stone_thud = soft_clip(np.sin(ph_thud) * np.minimum(1.0, dt / 0.0022) * np.exp(-dt * 28.0) * hg, 1.35) * 1.12
    stone_grit = fft_bandpass(bn, 70.0, 480.0, order=2.2) * np.minimum(1.0, dt / 0.0015) * np.exp(-dt * 38.0) * hg * 0.72

    # Hollow damped Clone plastoid pauldron/greave polymer knock
    pauldron = np.zeros(n, dtype=np.float64)
    add_modal_burst(pauldron, t_hit, [
        (255.0, 0.52, 46.0),
        (495.0, 0.36, 58.0),
        (920.0, 0.22, 78.0),
        (1460.0, 0.12, 105.0),
    ], rng, attack_s=0.0014, pitch_chirp=0.020)

    # 3. Heavy webbing, pouch & secondary armor plate settle (+60..165 ms)
    add_modal_burst(pauldron, 0.068, [(320.0, 0.24, 58.0), (680.0, 0.14, 82.0)], rng)
    add_modal_burst(pauldron, 0.112, [(275.0, 0.15, 65.0), (590.0, 0.09, 92.0)], rng)
    webbing_settle = fft_bandpass(pn, 190.0, 1220.0, order=2.2) * np.exp(-((t - 0.105) / 0.042) ** 2) * 0.42

    mix = soft_clip(webbing_in + stone_thud + stone_grit + pauldron * 0.85 + webbing_settle, 1.26)
    mix = temple_reverb(mix, rt60=0.28, wet=0.10, predelay_ms=7.0, bright=1400.0, seed=200306)
    mix = fft_bandpass(mix, 36.0, 2150.0, order=2.8)
    return write_wav("cover_snap_armor", fade_edges(mix, 1.5, 18.0), peak_db=-1.6)


def gen_grenade_pin_pull() -> Path:
    """0.18 s: crisp mechanical thermal-detonator thumb-switch click + low arming prime hum (NOT shrill!)."""
    dur = 0.18
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(200307)
    pn = pink_noise(n, rng)

    # 1. Machined titanium thumb-slider rail push (0..30 ms)
    rail = fft_bandpass(pn, 520.0, 2150.0, order=2.0) * np.exp(-((t - 0.014) / 0.009) ** 2) * 0.46

    # 2. Crisp two-stage mechanical thumb-switch detent CLICK-SNICK (0.024 s & 0.052 s)
    c1 = steel_click(n, t, 0.024, rng, body_hz=590.0, weight=1.08, dry_decay=160.0)
    c2 = steel_click(n, t, 0.052, rng, body_hz=420.0, weight=1.18, dry_decay=135.0)
    # Tiny damped titanium sphere chassis tick (not ringing, not shrill)
    shell = np.zeros(n, dtype=np.float64)
    add_modal_burst(shell, 0.025, [(1280.0, 0.18, 95.0), (2180.0, 0.09, 130.0)], rng, attack_s=0.0005)
    add_modal_burst(shell, 0.053, [(1140.0, 0.16, 88.0), (1960.0, 0.08, 125.0)], rng, attack_s=0.0005)

    # 3. Low baritone arming prime hum (0.056..0.176 s: warm 148->172 Hz thermal-core wake, <= 900 Hz, ZERO shrill beep!)
    tp = np.maximum(0.0, t - 0.056)
    pg = (t >= 0.056).astype(np.float64)
    u_p = np.clip(tp / 0.115, 0.0, 1.0)
    f_prime = 148.0 + 24.0 * (u_p ** 0.85)
    fm = 0.22 * np.sin(2.0 * math.pi * 49.0 * tp)
    ph_p = 2.0 * math.pi * np.cumsum(f_prime) / SR + fm
    prime_env = np.minimum(1.0, tp / 0.012) * np.minimum(1.0, np.maximum(0.0, (0.174 - t) / 0.032)) * pg
    prime_hum = (
        0.72 * np.sin(ph_p)
        + 0.34 * np.sin(2.0 * ph_p + 0.3)
        + 0.16 * np.sin(3.0 * ph_p + 0.8)
    ) * prime_env
    prime_hum = fft_bandpass(soft_clip(prime_hum, 1.38), 75.0, 880.0, order=2.8) * 0.34

    mix = soft_clip(rail * 1.15 + c1 * 1.25 + c2 * 1.35 + shell * 0.82 + prime_hum, 1.24)
    mix = fft_bandpass(mix, 55.0, 2700.0, order=2.8)
    return write_wav("grenade_pin_pull", fade_edges(mix, 0.8, 16.0), peak_db=-1.6)


GENERATORS: dict[str, Callable[[], Path]] = {
    "force_tk_lock": gen_force_tk_lock,
    "force_crush_build_loop": gen_force_crush_build_loop,
    "force_whip_throw": gen_force_whip_throw,
    "force_wall_splat": gen_force_wall_splat,
    "saber_parry_golden": gen_saber_parry_golden,
    "saber_guard_break": gen_saber_guard_break,
    "saber_unblockable_warn": gen_saber_unblockable_warn,
    "force_precision_evade": gen_force_precision_evade,
    "saber_whoosh_loop": gen_saber_whoosh_loop,
    "saber_ground_stab": gen_saber_ground_stab,
    "blaster_whiz_near_1": gen_blaster_whiz_near_1,
    "blaster_whiz_near_2": gen_blaster_whiz_near_2,
    "bolt_impact_stone_1": gen_bolt_impact_stone_1,
    "bolt_impact_stone_2": gen_bolt_impact_stone_2,
    "armor_plate_break": gen_armor_plate_break,
    "cover_snap_armor": gen_cover_snap_armor,
    "grenade_pin_pull": gen_grenade_pin_pull,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Synthesize Order 66 v2.0.0 AAA Benchmark SFX (17 WAVs).")
    parser.add_argument("--only", nargs="*", help="Optional subset of stem names to generate.")
    args = parser.parse_args()

    selected = list(GENERATORS.keys())
    if args.only:
        unknown = [s for s in args.only if s not in GENERATORS]
        if unknown:
            print(f"ERROR: Unknown SFX stem(s): {unknown}")
            return 1
        selected = args.only

    print(f"=== ORDER 66 v2.0.0 AAA BENCHMARK SFX SYNTHESIS ({len(selected)} WAVs) ===")
    for stem in selected:
        GENERATORS[stem]()
    print(f"DONE: Generated {len(selected)} WAV assets in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
