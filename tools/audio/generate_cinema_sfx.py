"""Cinema-Grade Physical-Modeling & Multi-Layered SFX Synthesizer for Order 66 (v1.19.0).

Replaces all legacy primitive Day-1 sine/white-noise assets in assets/audio/ with
multi-layered Episode III / Battlefront II / Jedi: Survivor sound design:
  - Force Powers (seismic Force Push x2, gravitic Charge, reverse-whip Pull, seamless Grab loop)
  - Footsteps (501st Plastoid Boots on Marble x3, Agile Jedi Leather & Robes x3)
  - Movement & Ragdoll Impacts (Doppler Dodge Roll, 3-beat Parkour Vault, Plastoid Crunch x2)
  - Battlefront II Overheat / Active Cooling / Super Cool / Jam / Weapon Swap / Tactile Switch Click
  - Seamless Temple Ambience (Roaring Blaze + 50+ modeled embers, Nocturnal Coruscant Wind, High-Voltage Arc)
  - Orchestral Victory Stingers (Noble Jedi Brass/Strings & Ominous 501st Imperial Brass/War Drums)
  - Warm Orchestral Fallback Temple Ambient Theme (seamless 24s loop)

Runs in Blender 5.3's bundled Python (numpy 2.x, zero extra dependencies):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_cinema_sfx.py
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "assets" / "audio"


# ==============================================================================
# CORE VECTORIZED DSP PRIMITIVES (NumPy FFT / Modal / SVF / Hall Reverb)
# ==============================================================================

def write_wav(name: str, samples: np.ndarray, peak_db: float = -1.2) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0:
        return
    # Remove DC offset cleanly
    x = x - np.mean(x)
    peak = float(np.max(np.abs(x)))
    if peak > 1e-7:
        target = 10.0 ** (peak_db / 20.0)
        x = x * (target / peak)
    x = np.clip(x, -1.0, 1.0)
    pcm = (x * 32767.0).astype("<i2")
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    rms_db = 20.0 * math.log10(max(1e-7, float(np.sqrt(np.mean(x * x)))))
    print(f"[CINEMA SFX] {path.name:30s} | {x.size / SR:5.2f}s | peak={peak_db:5.1f} dB | rms={rms_db:5.1f} dB")


def soft_clip(x: np.ndarray, drive: float = 1.0, asym: float = 0.0) -> np.ndarray:
    y = np.tanh((x + asym) * drive) - math.tanh(asym * drive)
    return y / max(1e-6, math.tanh(drive))


def fft_bandpass(x: np.ndarray, f_lo: float, f_hi: float, order: float = 2.0) -> np.ndarray:
    """Zero-ringing smooth Butterworth-like spectral bandpass/lowpass/highpass."""
    n = x.size
    n_fft = 1 << (n - 1).bit_length()
    X = np.fft.rfft(x, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / SR)
    gain = np.ones_like(freqs)
    if f_lo > 0.0:
        f_safe = np.maximum(freqs, 1e-3)
        gain *= 1.0 / np.sqrt(1.0 + (f_lo / f_safe) ** (2.0 * order))
    if f_hi > 0.0 and f_hi < SR * 0.49:
        gain *= 1.0 / np.sqrt(1.0 + (freqs / f_hi) ** (2.0 * order))
    y = np.fft.irfft(X * gain, n=n_fft)[:n]
    return y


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


def time_varying_bandpass(x: np.ndarray, freq_curve: np.ndarray, q: float = 2.2) -> np.ndarray:
    """Fast chunked STFT/overlap-add time-varying resonant bandpass (100% vectorized, smooth sweeps)."""
    n = x.size
    hop = 256
    win_len = 1024
    win = np.hanning(win_len)
    pad = win_len
    xp = np.pad(x, (pad, pad))
    out = np.zeros(xp.size, dtype=np.float64)
    wsum = np.zeros(xp.size, dtype=np.float64)
    freqs = np.fft.rfftfreq(win_len, 1.0 / SR)
    pos = 0
    while pos + win_len <= xp.size:
        center = max(0, min(n - 1, pos + win_len // 2 - pad))
        fc = float(max(25.0, min(SR * 0.44, freq_curve[center])))
        bw = max(18.0, fc / max(0.35, q))
        seg = xp[pos:pos + win_len] * win
        S = np.fft.rfft(seg)
        # Smooth resonant bell curve in frequency domain
        dist = (freqs - fc) / (bw * 0.65)
        H = 1.0 / np.sqrt(1.0 + dist * dist * dist * dist)
        y_seg = np.fft.irfft(S * H, n=win_len) * win
        out[pos:pos + win_len] += y_seg
        wsum[pos:pos + win_len] += win * win
        pos += hop
    out = out / np.maximum(wsum, 1e-6)
    return out[pad:pad + n]


def temple_reverb(x: np.ndarray, rt60: float = 0.9, wet: float = 0.25, predelay_ms: float = 16.0, bright: float = 4200.0, seed: int = 77) -> np.ndarray:
    """Smooth Jedi Temple marble hall convolution reverb using velvet-noise early reflections + diffused tail."""
    rng = np.random.default_rng(seed)
    ir_len = int(SR * min(2.4, rt60 * 1.15))
    ir = np.zeros(ir_len, dtype=np.float64)
    # Early reflections (marble columns & vaulted ceiling)
    taps = [(0.011, 0.55), (0.019, -0.44), (0.031, 0.36), (0.047, -0.28), (0.068, 0.21), (0.092, -0.15)]
    pre = int(SR * predelay_ms / 1000.0)
    for dt, amp in taps:
        idx = pre + int(dt * SR)
        if idx < ir_len:
            ir[idx] += amp
    # Dense exponential diffuse tail
    t = np.arange(ir_len) / SR
    tail_env = np.exp(-6.9078 * np.maximum(0.0, t - predelay_ms / 1000.0) / max(0.08, rt60))
    tail_env[:pre] = 0.0
    diffuse = rng.standard_normal(ir_len) * tail_env * 0.14
    diffuse = fft_bandpass(diffuse, 75.0, bright, order=1.5)
    ir += diffuse
    ir /= max(1e-6, float(np.sqrt(np.sum(ir * ir))))
    # Fast FFT convolution
    n_out = x.size + ir_len - 1
    n_fft = 1 << (n_out - 1).bit_length()
    conv = np.fft.irfft(np.fft.rfft(x, n=n_fft) * np.fft.rfft(ir, n=n_fft), n=n_fft)[:x.size]
    return x * (1.0 - wet * 0.45) + conv * wet


def make_seamless_loop(x: np.ndarray, xfade_sec: float = 0.45) -> np.ndarray:
    """Equal-power overlap-add seamless loop (zero clicks, zero volume dip)."""
    xf = int(SR * xfade_sec)
    if x.size <= xf * 2:
        return x
    body = x[:-xf].copy()
    tail = x[-xf:]
    theta = np.linspace(0.0, math.pi * 0.5, xf)
    body[:xf] = body[:xf] * np.sin(theta) + tail * np.cos(theta)
    return body


def add_modal_burst(buf: np.ndarray, start_s: float, freqs: list[tuple[float, float, float]], jitter_rng: np.random.Generator | None = None) -> None:
    """Add decaying damped physical-mode resonances (marble, steel, polycarbonate armor, glass)."""
    i0 = int(start_s * SR)
    if i0 >= buf.size:
        return
    rem = buf.size - i0
    t = np.arange(rem) / SR
    acc = np.zeros(rem, dtype=np.float64)
    for f, amp, decay in freqs:
        ph = float(jitter_rng.uniform(0.0, 2.0 * math.pi)) if jitter_rng is not None else 0.0
        # Slight initial pitch drop (impact stiffness transient)
        f_inst = f * (1.0 + 0.035 * np.exp(-t * 140.0))
        phase = ph + 2.0 * math.pi * np.cumsum(f_inst) / SR
        atk = np.minimum(1.0, t / 0.0012)
        acc += amp * np.sin(phase) * np.exp(-t * decay) * atk
    buf[i0:] += acc


def fade_edges(x: np.ndarray, fi_ms: float = 3.0, fo_ms: float = 18.0) -> np.ndarray:
    out = x.copy()
    fi = min(int(SR * fi_ms / 1000.0), out.size // 4)
    fo = min(int(SR * fo_ms / 1000.0), out.size // 3)
    if fi > 1:
        out[:fi] *= np.linspace(0.0, 1.0, fi)
    if fo > 1:
        out[-fo:] *= np.linspace(1.0, 0.0, fo)
    return out


# ==============================================================================
# 1. FORCE POWERS (Episode III / Jedi: Survivor Seismic Telekinesis)
# ==============================================================================

def gen_force_push_charge() -> None:
    dur = 1.35
    n = int(SR * dur)
    t = np.arange(n) / SR
    u = t / dur
    rng = np.random.default_rng(1901)

    # Layer 1: Deep gravitic pressure build (36 -> 84 Hz + sub fifth)
    f_sub = 36.0 + 48.0 * (u ** 1.75)
    ph1 = 2.0 * np.pi * np.cumsum(f_sub) / SR
    ph2 = 2.0 * np.pi * np.cumsum(f_sub * 1.503) / SR
    ph3 = 2.0 * np.pi * np.cumsum(f_sub * 2.008) / SR
    sub = (0.58 * np.sin(ph1) + 0.28 * np.sin(ph2) + 0.14 * np.sin(ph3)) * (0.18 + 0.82 * (u ** 1.25))
    sub = soft_clip(sub, 1.45)

    # Layer 2: Dual swirling inward air-vortex (sweeping resonant bandpass pink noise)
    pn1 = pink_noise(n, rng)
    pn2 = pink_noise(n, rng)
    vortex_lo = time_varying_bandpass(pn1, 130.0 + 460.0 * (u ** 1.5), q=2.6) * (0.20 + 0.80 * (u ** 1.1))
    vortex_hi = time_varying_bandpass(pn2, 420.0 + 1450.0 * (u ** 2.1), q=3.8) * (u ** 1.5)
    # Slow breathing Force modulation
    swirl_mod = 0.72 + 0.28 * np.sin(2.0 * np.pi * (3.2 + 5.5 * u) * t)

    # Layer 3: Subtle crystalline Force tension shimmer (tightening glass resonance)
    shimmer = np.zeros(n)
    for k, ratio in enumerate((4.0, 6.01, 9.02)):
        fk = (52.0 + 38.0 * (u ** 1.8)) * ratio
        pk = 2.0 * np.pi * np.cumsum(fk) / SR
        shimmer += (0.09 / (k + 1)) * np.sin(pk) * (u ** 1.9)

    mix = sub * 0.65 + (vortex_lo * 0.55 + vortex_hi * 0.34) * swirl_mod + shimmer * 0.38
    mix *= np.minimum(1.0, t / 0.06) * (1.0 - 0.12 * np.maximum(0.0, (u - 0.92) / 0.08))
    mix = temple_reverb(mix, rt60=0.75, wet=0.22, predelay_ms=14.0, bright=3200.0, seed=1901)
    write_wav("force_push_charge", fade_edges(mix, 8.0, 22.0), peak_db=-2.0)


def gen_force_push_release(variant: int = 1) -> None:
    dur = 1.18
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1910 + variant * 37)
    p_shift = 1.0 if variant == 1 else 0.935

    # Layer 1: Razor-tight pre-vacuum suck & supersonic concussive air-crack at t=0.012s
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)
    pre_suck = fft_bandpass(pn, 350.0, 2200.0) * np.exp(-((t - 0.014) / 0.009) ** 2) * (t < 0.022) * 0.55
    crack_t = np.maximum(0.0, t - 0.014)
    crack_gate = (t >= 0.012).astype(np.float64)
    crack = fft_bandpass(wn, 750.0, 6800.0, order=1.8) * np.exp(-crack_t * 48.0) * crack_gate * 1.15

    # Layer 2: Seismic chest-thumping Episode III sub-bass shockwave dive (168 -> 30 Hz!)
    f_boom = (138.0 * np.exp(-crack_t * 11.5) + 30.0) * p_shift
    ph_boom = 2.0 * np.pi * np.cumsum(f_boom) / SR
    sub_env = np.minimum(1.0, crack_t / 0.004) * np.exp(-crack_t * 3.6) * crack_gate
    sub = (0.72 * np.sin(ph_boom) + 0.34 * np.sin(ph_boom * 1.98) + 0.16 * np.sin(ph_boom * 0.502)) * sub_env
    sub = soft_clip(sub, 2.0, asym=0.08)

    # Layer 3: Massive directional concussive air-wall displacement whoosh (1850 -> 140 Hz downward sweep!)
    sweep_f = (1650.0 * np.exp(-crack_t * 5.2) + 135.0) * p_shift
    whoosh = time_varying_bandpass(pn, sweep_f, q=1.55) * np.exp(-crack_t * 3.2) * np.minimum(1.0, crack_t / 0.015) * crack_gate

    # Layer 4: Rolling granite hall air-pressure rumble tail
    rumble = fft_bandpass(bn, 28.0, 180.0, order=2.0) * np.exp(-crack_t * 2.5) * np.minimum(1.0, crack_t / 0.025) * crack_gate

    mix = pre_suck + crack * 0.72 + sub * 1.10 + whoosh * 0.88 + rumble * 0.58
    mix = soft_clip(mix, 1.35)
    mix = temple_reverb(mix, rt60=1.05, wet=0.30, predelay_ms=18.0, bright=2800.0, seed=1910 + variant)
    name = "force_push_release" if variant == 1 else f"force_push_release_{variant}"
    write_wav(name, fade_edges(mix, 2.0, 45.0), peak_db=-0.8)


def gen_force_pull() -> None:
    dur = 0.78
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1920)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # Stage 1 (0..0.24s): Swift reverse-suction telekinetic air-inrush whip (260 -> 2100 Hz!)
    u1 = np.clip(t / 0.25, 0.0, 1.0)
    inrush_f = 240.0 + 1950.0 * (u1 ** 1.65)
    inrush_env = (u1 ** 1.35) * np.exp(-np.maximum(0.0, t - 0.22) * 14.0)
    inrush = time_varying_bandpass(pn, inrush_f, q=2.1) * inrush_env * 1.15

    # Stage 2 (t=0.21s): Heavy magnetic gravitic catch-thump (145 -> 42 Hz!)
    tc = np.maximum(0.0, t - 0.20)
    c_gate = (t >= 0.20).astype(np.float64)
    f_catch = 108.0 * np.exp(-tc * 18.0) + 42.0
    ph_catch = 2.0 * np.pi * np.cumsum(f_catch) / SR
    catch_env = np.minimum(1.0, tc / 0.005) * np.exp(-tc * 6.8) * c_gate
    catch = soft_clip((0.75 * np.sin(ph_catch) + 0.35 * np.sin(ph_catch * 2.02)) * catch_env, 1.6)
    catch_snap = fft_bandpass(rng.standard_normal(n), 900.0, 4200.0) * np.exp(-tc * 44.0) * c_gate * 0.45

    # Stage 3: Settling gravity air-wobble tail
    wobble = fft_bandpass(bn, 45.0, 260.0) * np.exp(-tc * 4.5) * c_gate * (0.7 + 0.3 * np.sin(2.0 * np.pi * 11.0 * tc))

    mix = inrush * 0.85 + catch * 0.95 + catch_snap + wobble * 0.50
    mix = temple_reverb(mix, rt60=0.80, wet=0.25, predelay_ms=14.0, bright=3200.0, seed=1920)
    write_wav("force_pull", fade_edges(mix, 4.0, 35.0), peak_db=-1.2)


def gen_force_grab_loop() -> None:
    loop_dur = 2.40
    xfade = 0.45
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(1930)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # Layer 1: Deep suspended gravitic pressure field (44 Hz + 46.1 Hz slow organic beating)
    sub = (
        0.52 * np.sin(2.0 * np.pi * 44.0 * t)
        + 0.32 * np.sin(2.0 * np.pi * 46.1 * t + 0.6)
        + 0.16 * np.sin(2.0 * np.pi * 88.0 * t + 1.1)
    )
    sub = soft_clip(sub, 1.45) * (0.85 + 0.15 * np.sin(2.0 * np.pi * 0.85 * t))

    # Layer 2: Orbiting telekinetic air-eddies (two slowly drifting resonant wind bands!)
    f_eddy1 = 210.0 + 95.0 * np.sin(2.0 * np.pi * 0.62 * t)
    f_eddy2 = 640.0 + 210.0 * np.cos(2.0 * np.pi * 0.43 * t + 0.9)
    eddy1 = time_varying_bandpass(pn, f_eddy1, q=3.2) * 0.58
    eddy2 = time_varying_bandpass(pn, f_eddy2, q=4.5) * 0.24

    # Layer 3: Deep atmospheric rumble + whisper-soft levitation grit
    rumble = fft_bandpass(bn, 32.0, 140.0) * 0.45
    grit = fft_bandpass(pn, 1100.0, 2800.0) * (0.04 + 0.04 * np.sin(2.0 * np.pi * 3.7 * t))

    mix = sub * 0.55 + eddy1 + eddy2 + rumble + grit
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("force_grab_loop", looped, peak_db=-4.0)


# ==============================================================================
# 2. FOOTSTEPS, MOVEMENT & RAGDOLL ARMOR IMPACTS (Round-Robin Foley)
# ==============================================================================

def gen_footstep_trooper(variant: int = 1) -> None:
    """501st Phase II Clone Trooper plastoid boot on Jedi Temple marble (3 organic variants)."""
    dur = 0.22
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2100 + variant * 53)
    p = (1.0, 0.94, 1.07)[variant - 1]
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Solid rubberized boot heel strike on stone marble (0..38 ms)
    f_heel = (108.0 * np.exp(-t * 58.0) + 54.0) * p
    ph_heel = 2.0 * np.pi * np.cumsum(f_heel) / SR
    heel_thud = np.sin(ph_heel) * np.exp(-t * 38.0) * np.minimum(1.0, t / 0.002) * 0.85

    # 2. Crisp marble floor contact transient + stone tap modes
    marble_tap = fft_bandpass(wn, 650.0, 3400.0, order=1.6) * np.exp(-t * 68.0) * np.minimum(1.0, t / 0.001) * 0.72
    modes = np.zeros(n)
    add_modal_burst(modes, 0.001, [
        (410.0 * p, 0.22, 62.0),
        (1180.0 * p, 0.16, 85.0),
        (2460.0 * p, 0.09, 115.0),
    ], rng)

    # 3. Forefoot sole roll at +32..46 ms
    t_toe = 0.034 + (variant - 1) * 0.006
    dt_toe = np.maximum(0.0, t - t_toe)
    toe_gate = (t >= t_toe).astype(np.float64)
    toe_thud = fft_bandpass(pn, 140.0, 950.0) * np.exp(-dt_toe * 52.0) * toe_gate * 0.42

    # 4. Signature Battlefront II Phase II plastoid shin/belt micro-clack (tactile, subtle!)
    clack = np.zeros(n)
    t_clack = 0.022 + (variant % 2) * 0.016
    add_modal_burst(clack, t_clack, [
        (1580.0 * p, 0.13, 95.0),
        (2720.0 * p, 0.09, 125.0),
        (4120.0 * p, 0.05, 160.0),
    ], rng)
    # Tiny leather/undersuit rub
    cloth = fft_bandpass(pn, 900.0, 2600.0) * np.exp(-((t - 0.055) / 0.028) ** 2) * 0.12

    mix = heel_thud + marble_tap + modes + toe_thud + clack * 0.75 + cloth
    mix = temple_reverb(mix, rt60=0.35, wet=0.14, predelay_ms=8.0, bright=3400.0, seed=2100 + variant)
    name = "footstep_trooper" if variant == 1 else f"footstep_trooper_{variant}"
    write_wav(name, fade_edges(mix, 1.0, 14.0), peak_db=-2.8)


def gen_footstep_jedi(variant: int = 1) -> None:
    """Agile Jedi leather boot + soft wool cloak swish on Temple marble (3 organic variants)."""
    dur = 0.21
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2200 + variant * 61)
    p = (1.0, 1.06, 0.93)[variant - 1]
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Soft damped leather boot pad on polished marble
    f_pad = (82.0 * np.exp(-t * 62.0) + 46.0) * p
    ph = 2.0 * np.pi * np.cumsum(f_pad) / SR
    thud = np.sin(ph) * np.exp(-t * 44.0) * np.minimum(1.0, t / 0.0025) * 0.72
    sole = fft_bandpass(wn, 480.0, 2300.0, order=1.5) * np.exp(-t * 78.0) * np.minimum(1.0, t / 0.002) * 0.44

    # 2. Delicate leather scuff on marble at toe-off (+35ms)
    t_scuff = 0.036 + (variant - 1) * 0.005
    dt = np.maximum(0.0, t - t_scuff)
    scuff = fft_bandpass(pn, 1200.0, 3800.0) * np.exp(-dt * 62.0) * (t >= t_scuff) * 0.24

    # 3. Flowing wool Jedi cloak / tunic whisper swish
    robe = fft_bandpass(pn, 650.0, 2400.0) * np.exp(-((t - 0.068) / 0.042) ** 2) * 0.28

    mix = thud + sole + scuff + robe
    mix = temple_reverb(mix, rt60=0.32, wet=0.13, predelay_ms=8.0, bright=2800.0, seed=2200 + variant)
    name = "footstep_jedi" if variant == 1 else f"footstep_jedi_{variant}"
    write_wav(name, fade_edges(mix, 1.5, 14.0), peak_db=-3.5)


def gen_dodge_roll() -> None:
    """Acrobatic combat dodge: push-off scuff + curved Doppler air-whoosh + heavy robe snap + landing plant."""
    dur = 0.50
    n = int(SR * dur)
    t = np.arange(n) / SR
    u = t / dur
    rng = np.random.default_rng(2301)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Initial boot push-off scuff (t=0.01s)
    push = fft_bandpass(pn, 550.0, 2800.0) * np.exp(-t * 42.0) * np.minimum(1.0, t / 0.004) * 0.45

    # 2. Curved Doppler air rush (170 -> 1180 -> 210 Hz)
    arc = np.sin(np.pi * np.clip((u - 0.04) / 0.78, 0.0, 1.0)) ** 1.35
    f_whoosh = 180.0 + 980.0 * arc
    whoosh = time_varying_bandpass(pn, f_whoosh, q=1.8) * arc * 0.95
    low_air = fft_bandpass(bn, 55.0, 240.0) * arc * 0.55

    # 3. Snapping heavy Jedi robe / combat gear cloth whip at mid-roll (t=0.18s)
    whip_env = np.exp(-((t - 0.19) / 0.055) ** 2)
    cloth_whip = fft_bandpass(pn, 1400.0, 4800.0) * whip_env * 0.52

    # 4. Grounded boot recovery plant at t=0.36s
    tl = np.maximum(0.0, t - 0.35)
    lg = (t >= 0.35).astype(np.float64)
    land = (
        np.sin(2.0 * np.pi * 76.0 * tl) * np.exp(-tl * 38.0) * 0.52
        + fft_bandpass(pn, 420.0, 2100.0) * np.exp(-tl * 54.0) * 0.32
    ) * lg

    mix = push + whoosh + low_air + cloth_whip + land
    mix = temple_reverb(mix, rt60=0.45, wet=0.16, predelay_ms=10.0, bright=3200.0, seed=2301)
    write_wav("dodge_roll", fade_edges(mix, 3.0, 24.0), peak_db=-1.8)


def gen_vault_climb() -> None:
    """3-beat tactile parkour vault/mantle: marble palm-slap -> cloth heave -> boot push-off."""
    dur = 0.52
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2310)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # Beat 1 (t=0.015s): Gloved hand slap onto marble ledge
    t1 = np.maximum(0.0, t - 0.012)
    g1 = (t >= 0.012).astype(np.float64)
    slap = (
        np.sin(2.0 * np.pi * 115.0 * t1) * np.exp(-t1 * 48.0) * 0.65
        + fft_bandpass(wn, 500.0, 2900.0) * np.exp(-t1 * 62.0) * 0.62
    ) * g1

    # Beat 2 (t=0.11..0.32s): Upward cloth/gear heave & rising air lift
    u2 = np.clip((t - 0.09) / 0.24, 0.0, 1.0)
    heave_env = np.sin(np.pi * u2) ** 1.1 * ((t >= 0.09) & (t <= 0.33))
    heave = time_varying_bandpass(pn, 320.0 + 780.0 * u2, q=1.9) * heave_env * 0.68

    # Beat 3 (t=0.32s): Firm boot vault push-off + subtle gear rattle
    t3 = np.maximum(0.0, t - 0.31)
    g3 = (t >= 0.31).astype(np.float64)
    push = (
        np.sin(2.0 * np.pi * 92.0 * t3) * np.exp(-t3 * 36.0) * 0.60
        + fft_bandpass(pn, 750.0, 3400.0) * np.exp(-t3 * 48.0) * 0.48
    ) * g3
    gear = np.zeros(n)
    add_modal_burst(gear, 0.315, [(1620.0, 0.14, 75.0), (2880.0, 0.08, 105.0)], rng)

    mix = slap + heave + push + gear
    mix = temple_reverb(mix, rt60=0.45, wet=0.16, predelay_ms=10.0, bright=3200.0, seed=2310)
    write_wav("vault_climb", fade_edges(mix, 2.0, 24.0), peak_db=-1.8)


def gen_melee_bash(variant: int = 1) -> None:
    """Visceral plastoid armor crunch & marble slam (used for melee bashes & Force-throw ragdoll impacts!)."""
    dur = 0.38
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2320 + variant * 41)
    p = 1.0 if variant == 1 else 0.92
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Fast pre-impact swing air zip (0..22 ms)
    zip_env = np.exp(-((t - 0.014) / 0.011) ** 2) * (t < 0.028)
    air_zip = fft_bandpass(pn, 350.0, 1800.0) * zip_env * 0.38

    # 2. Heavy gut-punch body impact drop (135 -> 40 Hz) at t=0.018s
    ti = np.maximum(0.0, t - 0.016)
    ig = (t >= 0.016).astype(np.float64)
    f_thud = (96.0 * np.exp(-ti * 26.0) + 40.0) * p
    ph = 2.0 * np.pi * np.cumsum(f_thud) / SR
    punch = np.sin(ph) * np.exp(-ti * 15.0) * np.minimum(1.0, ti / 0.002) * ig * 1.15
    punch = soft_clip(punch, 1.9, asym=0.10)

    # 3. Sharp plastoid/composite armor shell crack + DC-15 receiver clatter
    crack = fft_bandpass(wn, 750.0, 5200.0, order=1.5) * np.exp(-ti * 46.0) * np.minimum(1.0, ti / 0.001) * ig * 0.95
    armor = np.zeros(n)
    add_modal_burst(armor, 0.017, [
        (465.0 * p, 0.34, 34.0),
        (940.0 * p, 0.24, 48.0),
        (1780.0 * p, 0.18, 66.0),
        (3120.0 * p, 0.11, 95.0),
    ], rng)
    # Secondary rattle bounce (+52ms — plastoid plate settling!)
    add_modal_burst(armor, 0.068, [
        (1320.0 * p, 0.14, 72.0),
        (2480.0 * p, 0.09, 98.0),
    ], rng)

    # 4. Stone grit crunch
    grit = fft_bandpass(pn, 1400.0, 4600.0) * np.exp(-ti * 20.0) * ig * 0.35

    mix = air_zip + punch * 1.0 + crack * 0.72 + armor * 0.85 + grit
    mix = soft_clip(mix, 1.35)
    mix = temple_reverb(mix, rt60=0.58, wet=0.22, predelay_ms=12.0, bright=3400.0, seed=2320 + variant)
    name = "melee_bash" if variant == 1 else f"melee_bash_{variant}"
    write_wav(name, fade_edges(mix, 1.5, 22.0), peak_db=-1.0)


# ==============================================================================
# 3. BATTLEFRONT II OVERHEAT, ACTIVE COOLING, WEAPON SWAP & TACTICAL CLICK
# ==============================================================================

def gen_blaster_overheat() -> None:
    """Battlefront II (2017) DC-15S thermal overheat: steel breech pop + pressurized cryo-steam blowout + industrial fault pulse."""
    dur = 0.96
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2401)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Sharp mechanical heat-sink breech pop-open (t=0.005s)
    breech = np.zeros(n)
    add_modal_burst(breech, 0.004, [
        (210.0, 0.55, 38.0),
        (780.0, 0.32, 58.0),
        (1980.0, 0.24, 78.0),
        (3650.0, 0.14, 110.0),
    ], rng)

    # 2. High-pressure scorching steam/coolant discharge sweeping 5400 -> 1500 Hz
    ts = np.maximum(0.0, t - 0.018)
    sg = (t >= 0.018).astype(np.float64)
    steam_f = 3900.0 * np.exp(-ts * 2.8) + 1450.0
    flutter = 0.82 + 0.18 * np.sin(2.0 * np.pi * (28.0 - 14.0 * np.minimum(1.0, ts)) * ts)
    steam = time_varying_bandpass(wn, steam_f, q=1.1) * np.minimum(1.0, ts / 0.018) * np.exp(-ts * 2.9) * sg * flutter * 1.15
    # Low turbulent exhaust whoosh underneath
    exhaust = fft_bandpass(pn, 180.0, 950.0) * np.minimum(1.0, ts / 0.025) * np.exp(-ts * 3.4) * sg * 0.48

    # 3. Subtle Republic industrial thermal lockout pulse (damped warm FM pair, zero cartoon siren!)
    pulse = np.zeros(n)
    for pt, f0 in ((0.035, 620.0), (0.145, 495.0)):
        dt = np.maximum(0.0, t - pt)
        g = (t >= pt).astype(np.float64)
        mod = 0.45 * np.sin(2.0 * np.pi * f0 * 1.5 * dt) * np.exp(-dt * 28.0)
        pulse += np.sin(2.0 * np.pi * f0 * dt + mod) * np.exp(-dt * 26.0) * np.minimum(1.0, dt / 0.004) * g * 0.28

    mix = breech * 0.92 + steam * 0.82 + exhaust + pulse
    mix = soft_clip(mix, 1.25)
    write_wav("blaster_overheat", fade_edges(mix, 1.5, 35.0), peak_db=-1.2)


def gen_blaster_cool_success() -> None:
    """Battlefront II (2017) Blue-Zone active cooling flush: cryo snap-purge + machined bolt slam + crisp glassy lock."""
    dur = 0.44
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2410)
    wn = rng.standard_normal(n)

    # 1. Crisp pressurized cryo-air snap-purge (0..110 ms)
    purge = time_varying_bandpass(wn, 5800.0 - 2400.0 * np.minimum(1.0, t / 0.14), q=1.4) * np.exp(-t * 24.0) * np.minimum(1.0, t / 0.004) * 0.92

    # 2. Tactile machined DC-15S heat-sink bolt snap back into battery at t=0.075s
    bolt = np.zeros(n)
    add_modal_burst(bolt, 0.072, [
        (195.0, 0.52, 46.0),
        (1240.0, 0.30, 74.0),
        (2680.0, 0.24, 96.0),
        (4450.0, 0.12, 130.0),
    ], rng)

    # 3. Clean, classy glassy Republic HUD confirmation harmonic (damped crystal overtones, zero 8-bit beep!)
    chime = np.zeros(n)
    add_modal_burst(chime, 0.082, [
        (1046.5, 0.22, 11.5),   # C6
        (1567.98, 0.18, 13.0),  # G6
        (2093.0, 0.09, 16.5),   # C7 shimmer
    ], rng)
    chime = fft_bandpass(chime, 500.0, 6500.0)

    mix = purge * 0.78 + bolt * 0.95 + chime * 0.72
    mix = temple_reverb(mix, rt60=0.35, wet=0.14, predelay_ms=8.0, bright=4800.0, seed=2410)
    write_wav("blaster_cool_success", fade_edges(mix, 1.5, 24.0), peak_db=-1.2)


def gen_blaster_super_cool() -> None:
    """Battlefront II (2017) Gold-Zone super-cooling overcharge: cryo blast + magnetic rail lock + luminous plasma surge."""
    dur = 0.72
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2420)
    wn = rng.standard_normal(n)
    pn = pink_noise(n, rng)

    # 1. Sharp cryo-vent release + heavy magnetic rail slam
    cryo = time_varying_bandpass(wn, 6400.0 - 2800.0 * np.minimum(1.0, t / 0.16), q=1.5) * np.exp(-t * 19.0) * np.minimum(1.0, t / 0.004) * 0.85
    rail = np.zeros(n)
    add_modal_burst(rail, 0.068, [
        (165.0, 0.65, 34.0),
        (680.0, 0.34, 52.0),
        (1820.0, 0.26, 72.0),
        (3620.0, 0.15, 98.0),
    ], rng)

    # 2. Rising magnetic plasma capacitor overcharge swell (0.07..0.42s)
    tc = np.maximum(0.0, t - 0.065)
    cg = (t >= 0.065).astype(np.float64)
    f_cap = 220.0 + 360.0 * (1.0 - np.exp(-tc * 6.5))
    ph_cap = 2.0 * np.pi * np.cumsum(f_cap) / SR
    cap_env = np.minimum(1.0, tc / 0.04) * np.exp(-tc * 4.8) * cg
    cap = soft_clip((0.55 * np.sin(ph_cap) + 0.25 * np.sin(ph_cap * 1.5) + 0.15 * np.sin(ph_cap * 2.0)) * cap_env, 1.35)

    # 3. Shimmering golden harmonic crystal chord bloom (warm & cinematic, NOT arcade beeps!)
    bloom = np.zeros(n)
    add_modal_burst(bloom, 0.088, [
        (587.33, 0.22, 5.2),    # D5
        (880.00, 0.20, 5.8),    # A5
        (1174.66, 0.18, 6.4),   # D6
        (1479.98, 0.15, 7.2),   # F#6
        (2349.32, 0.08, 9.5),   # D7 crystalline air
    ], rng)
    air_bloom = fft_bandpass(pn, 2200.0, 7200.0) * np.minimum(1.0, tc / 0.06) * np.exp(-tc * 5.8) * cg * 0.22

    mix = cryo * 0.68 + rail * 0.88 + cap * 0.62 + bloom * 0.78 + air_bloom
    mix = temple_reverb(mix, rt60=0.65, wet=0.22, predelay_ms=12.0, bright=5200.0, seed=2420)
    write_wav("blaster_super_cool", fade_edges(mix, 1.5, 32.0), peak_db=-1.0)


def gen_blaster_cool_fail() -> None:
    """Battlefront II (2017) mistimed active-cool jam: dual dead-bolt mechanical stall + choked steam spit."""
    dur = 0.34
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2430)
    wn = rng.standard_normal(n)

    # Heavy double mechanical bolt-jam clunk (46 ms apart)
    jam = np.zeros(n)
    add_modal_burst(jam, 0.004, [
        (155.0, 0.65, 42.0),
        (520.0, 0.36, 58.0),
        (1180.0, 0.22, 82.0),
    ], rng)
    add_modal_burst(jam, 0.052, [
        (128.0, 0.72, 34.0),
        (410.0, 0.38, 48.0),
        (920.0, 0.20, 74.0),
    ], rng)

    # Short choked steam spit
    spit = fft_bandpass(wn, 1800.0, 4800.0) * np.exp(-t * 34.0) * np.minimum(1.0, t / 0.004) * 0.42
    # Muted tactile fault thud (dark industrial pulse, NOT Atari buzzer!)
    fault = np.sin(2.0 * np.pi * (145.0 - 45.0 * np.minimum(1.0, t / 0.22)) * t) * np.exp(-t * 14.0) * 0.35

    mix = soft_clip(jam * 0.95 + spit + fault, 1.4)
    write_wav("blaster_cool_fail", fade_edges(mix, 1.5, 22.0), peak_db=-1.5)


def gen_weapon_swap() -> None:
    """Two-stage Clone weapon draw: magnetic holster unclip -> armor sling slide -> steel receiver lock-in."""
    dur = 0.30
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2440)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # Stage 1 (t=0.012s): Holster polymer/magnetic release snap
    s1 = np.zeros(n)
    add_modal_burst(s1, 0.010, [
        (680.0, 0.28, 75.0),
        (1840.0, 0.26, 95.0),
        (3420.0, 0.14, 125.0),
    ], rng)

    # Stage 2 (t=0.04..0.15s): Textured armor/sling brush slide
    slide_env = np.exp(-((t - 0.095) / 0.045) ** 2)
    slide = time_varying_bandpass(pn, 900.0 + 1100.0 * np.clip(t / 0.16, 0.0, 1.0), q=1.8) * slide_env * 0.38

    # Stage 3 (t=0.155s): Crisp machined steel DC-15S / DC-17 power-cell prime & bolt lock-in
    s3 = np.zeros(n)
    add_modal_burst(s3, 0.152, [
        (215.0, 0.56, 44.0),
        (1420.0, 0.34, 72.0),
        (2890.0, 0.28, 92.0),
        (4650.0, 0.14, 125.0),
    ], rng)
    s3_click = fft_bandpass(wn, 2400.0, 6500.0) * np.exp(-np.maximum(0.0, t - 0.152) * 85.0) * (t >= 0.152) * 0.45

    mix = s1 * 0.85 + slide + s3 * 0.95 + s3_click
    write_wav("weapon_swap", fade_edges(mix, 1.0, 18.0), peak_db=-1.8)


def gen_flashlight_click() -> None:
    """Ultra-crisp tactical micro-switch click (used for helmet flashlight & EVERY UI/Customizer button!)."""
    dur = 0.075
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2450)
    wn = rng.standard_normal(n)

    # Dual-stage leaf-spring tactile snap (release at 1.5ms + seated catch at 7.5ms — zero piercing sine beep!)
    body = np.zeros(n)
    add_modal_burst(body, 0.001, [
        (540.0, 0.36, 165.0),
        (1920.0, 0.26, 210.0),
        (3680.0, 0.18, 260.0),
    ], rng)
    add_modal_burst(body, 0.0075, [
        (420.0, 0.42, 145.0),
        (2480.0, 0.28, 195.0),
        (4350.0, 0.14, 245.0),
    ], rng)
    snap = fft_bandpass(wn, 1600.0, 7200.0, order=1.5) * np.exp(-t * 240.0) * np.minimum(1.0, t / 0.0006) * 0.55

    mix = body * 0.90 + snap * 0.65
    write_wav("flashlight_click", fade_edges(mix, 0.4, 8.0), peak_db=-2.8)


# ==============================================================================
# 4. WORLD ATMOSPHERE & HIGH-VOLTAGE SPARKS (100% Seamless Loops!)
# ==============================================================================

def gen_fire_crackle() -> None:
    """Seamless 4.5s Burning Jedi Temple roaring blaze + 55 physically modeled decaying ember snaps."""
    loop_dur = 4.50
    xfade = 0.55
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2501)
    bn = brown_noise(n, rng)
    pn = pink_noise(n, rng)
    wn = rng.standard_normal(n)

    # 1. Deep roaring flame convection draft (38..165 Hz slowly billowing)
    billow = 0.68 + 0.20 * np.sin(2.0 * np.pi * 0.44 * t + 0.5) + 0.12 * np.sin(2.0 * np.pi * 1.18 * t + 1.9)
    roar = fft_bandpass(bn, 36.0, 175.0, order=2.0) * billow * 0.92

    # 2. Warm licking fire-tongue mid flutter (240..1150 Hz irregularly modulated)
    lfo = fft_bandpass(rng.standard_normal(n), 0.5, 6.5, order=2.0)
    lfo = 0.55 + 0.45 * np.tanh(lfo * 1.8)
    flutter = fft_bandpass(pn, 220.0, 1180.0, order=1.6) * lfo * 0.52

    # 3. 58 physically modeled decaying wood/debris ember crackles & resin pops (NO single-sample clicks!)
    embers = np.zeros(n, dtype=np.float64)
    pop_times = rng.uniform(0.05, dur - 0.06, size=58)
    for pt in pop_times:
        i0 = int(pt * SR)
        plen = int(SR * rng.uniform(0.005, 0.022))
        if i0 + plen >= n:
            continue
        tp = np.arange(plen) / SR
        fc = float(rng.uniform(1650.0, 6200.0))
        decay = float(rng.uniform(160.0, 480.0))
        amp = float(rng.uniform(0.18, 0.72)) ** 1.35
        # Short resonant burst + hot sizzle tail
        burst = np.sin(2.0 * np.pi * fc * tp + rng.uniform(0, 6.28)) * 0.45 + wn[i0:i0 + plen] * 0.55
        burst *= np.exp(-tp * decay) * np.minimum(1.0, tp / 0.0005)
        embers[i0:i0 + plen] += burst * amp
    embers = fft_bandpass(embers, 1100.0, 7800.0, order=1.5)

    mix = roar * 0.88 + flutter * 0.52 + embers * 0.55
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("fire_crackle", looped, peak_db=-3.5)


def gen_night_wind() -> None:
    """Seamless 6.0s nocturnal Coruscant high-altitude temple spire breeze (ZERO silence dips!)."""
    loop_dur = 6.00
    xfade = 0.85
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2510)
    pn = pink_noise(n, rng)
    bn = brown_noise(n, rng)

    # 1. Deep continuous Coruscant skyline airstream / distant city hum bed (48..135 Hz)
    bed = fft_bandpass(bn, 42.0, 135.0, order=2.0) * (0.78 + 0.22 * np.sin(2.0 * np.pi * 0.22 * t)) * 0.78

    # 2. Dual slowly drifting nocturnal stone-archway wind gusts (170..460 Hz & 520..1250 Hz)
    f_g1 = 235.0 + 115.0 * np.sin(2.0 * np.pi * 0.166 * t + 0.4) + 45.0 * np.cos(2.0 * np.pi * 0.37 * t)
    g1 = time_varying_bandpass(pn, f_g1, q=2.6) * (0.65 + 0.35 * np.sin(2.0 * np.pi * 0.25 * t + 1.2)) * 0.62

    f_g2 = 760.0 + 280.0 * np.sin(2.0 * np.pi * 0.21 * t + 2.3)
    g2 = time_varying_bandpass(pn, f_g2, q=3.4) * (0.45 + 0.40 * np.sin(2.0 * np.pi * 0.31 * t + 0.7)) * 0.24

    mix = bed + g1 + g2
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("night_wind", looped, peak_db=-5.5)


def gen_cable_spark() -> None:
    """Crisp high-voltage Black Vault severed power-conduit arc + metallic shower sparks."""
    dur = 0.50
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2520)
    wn = rng.standard_normal(n)

    # 1. Sharp plasma arc discharge crack + 120 Hz mains sawtooth buzz with stutter gaps
    stutter = np.zeros(n)
    for t0, w in ((0.004, 0.055), (0.075, 0.090), (0.195, 0.045), (0.270, 0.065)):
        stutter += np.exp(-((t - (t0 + w * 0.4)) / (w * 0.45)) ** 2)
    stutter = np.clip(stutter, 0.0, 1.0) * np.exp(-t * 2.8)

    # Rich harmonic 120 Hz electrical arc buzz (filtered saw-like)
    arc_buzz = sum((1.0 / k) * np.sin(2.0 * np.pi * 120.0 * k * t + k * 0.7) for k in range(1, 14))
    arc_buzz = fft_bandpass(arc_buzz, 280.0, 5200.0, order=1.5) * stutter * 0.55

    # 2. High-frequency plasma crackle snap
    snap = fft_bandpass(wn, 2600.0, 9200.0, order=1.5) * stutter * 0.95
    initial_pop = fft_bandpass(wn, 900.0, 6800.0) * np.exp(-t * 68.0) * np.minimum(1.0, t / 0.001) * 0.92

    # 3. Delicate shower of hot sparks hitting the vault floor
    sparks = np.zeros(n)
    for st in rng.uniform(0.03, 0.42, size=18):
        i0 = int(st * SR)
        plen = int(SR * 0.008)
        if i0 + plen < n:
            tp = np.arange(plen) / SR
            sparks[i0:i0 + plen] += np.sin(2.0 * np.pi * rng.uniform(3800, 8200) * tp) * np.exp(-tp * 380.0) * rng.uniform(0.12, 0.35)

    mix = soft_clip(arc_buzz + snap * 0.85 + initial_pop + sparks, 1.4)
    mix = temple_reverb(mix, rt60=0.55, wet=0.22, predelay_ms=10.0, bright=4800.0, seed=2520)
    write_wav("cable_spark", fade_edges(mix, 1.0, 26.0), peak_db=-1.4)


# ==============================================================================
# 5. ORCHESTRAL VICTORY STINGERS & AMBIENT TEMPLE THEME
# ==============================================================================

def _brass_voice(t: np.ndarray, freq: float, env: np.ndarray, brightness: float = 0.75, vibrato_hz: float = 4.8, detune_cents: float = 0.0) -> np.ndarray:
    """Rich formant-shaped orchestral French horn / trombone voice with natural breath swell."""
    f = freq * (2.0 ** (detune_cents / 1200.0))
    vib = 1.0 + 0.0032 * np.sin(2.0 * np.pi * vibrato_hz * t) * np.minimum(1.0, t / 0.45)
    ph = 2.0 * np.pi * np.cumsum(f * vib) / SR
    # Brass harmonic spectrum scales dynamically with envelope (brass blare opens on swells!)
    sig = np.zeros_like(t)
    for k in range(1, 11):
        if f * k > SR * 0.42:
            break
        # Higher harmonics blossom as env rises (authentic lip-reed brass timbre)
        k_weight = (1.0 / (k ** (1.18 - 0.35 * brightness))) * (env ** (0.45 + 0.14 * k))
        sig += k_weight * np.sin(k * ph + k * 0.25)
    return sig


def _string_voice(t: np.ndarray, freq: float, env: np.ndarray, detune_cents: float = 0.0, seed: int = 1) -> np.ndarray:
    """Lush bowed orchestral cello / viola ensemble section (3 micro-detuned bowed layers)."""
    rng = np.random.default_rng(seed)
    out = np.zeros_like(t)
    for c_off in (-7.0, 0.0, 6.5):
        f = freq * (2.0 ** ((detune_cents + c_off) / 1200.0))
        vib_f = float(rng.uniform(4.9, 5.6))
        vib = 1.0 + 0.0042 * np.sin(2.0 * np.pi * vib_f * t + rng.uniform(0, 6.28)) * np.minimum(1.0, t / 0.35)
        ph = 2.0 * np.pi * np.cumsum(f * vib) / SR
        v = np.zeros_like(t)
        for k in range(1, 9):
            if f * k > SR * 0.40:
                break
            v += (1.0 / (k ** 1.32)) * np.sin(k * ph + k * 0.4)
        out += v / 3.0
    return out * env


def _timpani_hit(buf: np.ndarray, start_s: float, freq: float, amp: float = 0.9, decay: float = 2.6, rng: np.random.Generator | None = None) -> None:
    """Deep resonant orchestral concert timpani strike with kettle-head pitch bend."""
    i0 = int(start_s * SR)
    if i0 >= buf.size:
        return
    rem = buf.size - i0
    t = np.arange(rem) / SR
    # Authentic stretched membrane pitch drop on impact
    f_t = freq * (1.0 + 0.16 * np.exp(-t * 28.0))
    ph = 2.0 * np.pi * np.cumsum(f_t) / SR
    atk = np.minimum(1.0, t / 0.005)
    # Timpani modal overtones: 1.0, 1.50 (fifth!), 1.98 (octave), 2.44
    drum = (
        0.72 * np.sin(ph) * np.exp(-t * decay)
        + 0.30 * np.sin(ph * 1.504) * np.exp(-t * (decay * 1.5))
        + 0.15 * np.sin(ph * 1.985) * np.exp(-t * (decay * 2.2))
        + 0.08 * np.sin(ph * 2.44) * np.exp(-t * (decay * 3.2))
    ) * atk
    if rng is not None:
        mallet = fft_bandpass(rng.standard_normal(rem), 90.0, 520.0) * np.exp(-t * 48.0) * 0.32
        drum += mallet
    buf[i0:] += soft_clip(drum, 1.35) * amp


def gen_victory_jedi() -> None:
    """Noble Jedi Temple Orchestral Resolution (Warm Bowed Strings, Solo French Horn, Soft Timpani Roll & Harp in D)."""
    dur = 4.30
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2601)
    mix = np.zeros(n, dtype=np.float64)
    pn = pink_noise(n, rng)

    # Lush cinematic orchestral string bed (slower warm bow swell + rosin air breath, no organ-like sudden block!)
    chords = [
        (0.00, 1.35, [116.54, 174.61, 233.08, 293.66], 0.50),             # Bb major (soft noble pickup)
        (0.92, 1.25, [130.81, 196.00, 261.63, 329.63], 0.64),             # C major (rising tension)
        (1.80, 2.45, [73.42, 146.83, 220.00, 293.66, 369.99, 440.00], 0.94),  # Radiant D Major resolution!
    ]
    for c_idx, (t0, clen, freqs, gain) in enumerate(chords):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(clen * SR))
        ts = np.arange(seg_n) / SR
        atk = np.minimum(1.0, ts / (0.34 if c_idx < 2 else 0.18)) ** 1.3
        rel = np.exp(-np.maximum(0.0, ts - clen * 0.36) * (2.6 if c_idx < 2 else 1.45))
        env = atk * rel * gain
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.8, seed=2601 + c_idx * 10 + fi) * 0.30
            if fi < 2:
                seg += _brass_voice(ts, f, env, brightness=0.58 if c_idx < 2 else 0.80, detune_cents=(fi - 1) * 4.0) * 0.24
        # Subtle acoustic bow/breath air texture
        seg += fft_bandpass(pn[i0:i0 + seg_n], 900.0, 3200.0) * env * 0.045
        mix[i0:i0 + seg_n] += seg

    # Expressive solo French horn Force-motif cadence (A3 -> D4 -> E4 -> F#4/A4!)
    melody = [
        (0.06, 0.95, 220.00, 0.55),   # A3
        (0.95, 0.92, 261.63, 0.72),   # C4
        (1.82, 2.35, 369.99, 0.92),   # F#4 (radiant major 3rd horn glow!)
        (1.86, 2.25, 440.00, 0.65),   # A4 (noble high fifth!)
    ]
    for m_idx, (t0, mlen, mf, mg) in enumerate(melody):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(mlen * SR))
        ts = np.arange(seg_n) / SR
        env = (np.minimum(1.0, ts / 0.16) ** 1.2) * np.exp(-np.maximum(0.0, ts - mlen * 0.32) * 1.55) * mg
        horn = _brass_voice(ts, mf, env, brightness=0.82, vibrato_hz=5.2, detune_cents=2.5) * 0.42
        mix[i0:i0 + seg_n] += horn

    # Soft cathedral timpani crescendo roll leading into triumphant D2 arrival at 1.80s!
    for ri in range(8):
        rt = 0.88 + ri * 0.11
        _timpani_hit(mix, rt, 110.0, amp=0.10 + ri * 0.038, decay=5.5, rng=rng)
    _timpani_hit(mix, 1.80, 73.42, amp=0.82, decay=1.85, rng=rng)

    # Shimmering concert harp arpeggio (D4 -> A4 -> D5 -> F#5 -> A5 -> D6)
    for hi, hf in enumerate((293.66, 440.00, 587.33, 739.99, 880.00, 1174.66)):
        add_modal_burst(mix, 1.82 + hi * 0.068, [(hf, 0.16, 2.4), (hf * 2.0, 0.06, 4.2)], rng)

    mix = fft_bandpass(mix, 32.0, 7200.0, order=1.5)
    mix = temple_reverb(mix, rt60=1.85, wet=0.42, predelay_ms=26.0, bright=3800.0, seed=2601)
    write_wav("victory_jedi", fade_edges(mix, 14.0, 200.0), peak_db=-1.2)


def gen_victory_trooper() -> None:
    """Ominous 501st / Operation Knightfall Imperial Brass & War-Drums Fanfare (D minor -> Eb Neapolitan -> Dm)."""
    dur = 4.20
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2620)
    mix = np.zeros(n, dtype=np.float64)

    # Dark tragic Imperial March-inspired cadence: Dm (0.0s) -> Eb/D Neapolitan dread (0.90s) -> Crushing Dm Unison (1.75s)
    chords = [
        (0.00, 0.98, [73.42, 110.00, 146.83, 174.61, 220.00], 0.80),    # Dark Dm
        (0.86, 0.96, [77.78, 116.54, 155.56, 196.00, 233.08], 0.86),    # Ominous Eb (Phrygian bII!)
        (1.72, 2.40, [36.71, 73.42, 110.00, 146.83, 174.61, 220.00, 293.66], 1.00),  # Crushing D minor final!
    ]
    for c_idx, (t0, clen, freqs, gain) in enumerate(chords):
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(clen * SR))
        ts = np.arange(seg_n) / SR
        atk = np.minimum(1.0, ts / 0.085)
        rel = np.exp(-np.maximum(0.0, ts - clen * 0.35) * (2.4 if c_idx < 2 else 1.45))
        env = atk * rel * gain
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            # Snarling low contrabass trombones & tubas (high brass brightness!)
            seg += _brass_voice(ts, f, env, brightness=0.92, vibrato_hz=4.2, detune_cents=(fi - 2) * 4.5) * 0.36
            if fi >= 2:
                seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.0, seed=2620 + c_idx * 10 + fi) * 0.16
        mix[i0:i0 + seg_n] += soft_clip(seg, 1.35)

    # Thunderous 501st war-drum / timpani triple-march hits echoing through the fallen Temple!
    _timpani_hit(mix, 0.00, 73.42, amp=0.82, decay=2.8, rng=rng)
    _timpani_hit(mix, 0.86, 77.78, amp=0.88, decay=2.6, rng=rng)
    _timpani_hit(mix, 1.52, 73.42, amp=0.65, decay=4.2, rng=rng)  # upbeat snare/tom pickup!
    _timpani_hit(mix, 1.72, 55.00, amp=1.05, decay=1.7, rng=rng)  # crushing downbeat!
    # Subtle military metallic snare/cymbal swell on final impact
    cym_i = int(1.72 * SR)
    tc = np.arange(n - cym_i) / SR
    cym = fft_bandpass(rng.standard_normal(n - cym_i), 2800.0, 9500.0) * np.exp(-tc * 2.2) * np.minimum(1.0, tc / 0.025) * 0.18
    mix[cym_i:] += cym

    mix = fft_bandpass(mix, 30.0, 7200.0, order=1.5)
    mix = temple_reverb(mix, rt60=1.75, wet=0.40, predelay_ms=28.0, bright=3600.0, seed=2620)
    write_wav("victory_trooper", fade_edges(mix, 6.0, 180.0), peak_db=-1.0)


def gen_temple_ambient_theme() -> None:
    """Lush 24-second seamless dark nocturnal orchestral fallback ambient bed (Cello/Viola choir + distant Horn)."""
    loop_dur = 24.0
    xfade = 2.0
    dur = loop_dur + xfade
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(2700)
    mix = np.zeros(n, dtype=np.float64)

    # 4 solemn 6-second dark D-minor bars (Dm -> Bbmaj7 -> Gm -> Asus4)
    bars = [
        (73.42, 110.00, 146.83, 174.61, 220.00),
        (58.27, 116.54, 146.83, 174.61, 233.08),
        (98.00, 116.54, 146.83, 196.00, 233.08),
        (55.00, 110.00, 146.83, 164.81, 220.00),
    ]
    bar_len = 6.0
    # Overlap bars slightly for seamless bowed legato transitions
    for b_idx in range(5):
        freqs = bars[b_idx % 4]
        t0 = b_idx * bar_len
        if t0 >= dur:
            break
        seg_len = min(dur - t0, bar_len + 1.4)
        i0 = int(t0 * SR)
        seg_n = min(n - i0, int(seg_len * SR))
        ts = np.arange(seg_n) / SR
        u = ts / seg_len
        env = np.sin(np.pi * u) ** 1.15
        seg = np.zeros(seg_n)
        for fi, f in enumerate(freqs):
            seg += _string_voice(ts, f, env, detune_cents=(fi - 2) * 3.0, seed=2700 + b_idx * 10 + fi) * 0.22
        # Soft distant French horn pedal on bar root
        seg += _brass_voice(ts, freqs[0] * 2.0, env * 0.55, brightness=0.45, vibrato_hz=4.4) * 0.16
        mix[i0:i0 + seg_n] += seg

    # Subtle nocturnal temple air bed underneath
    air = fft_bandpass(pink_noise(n, rng), 90.0, 420.0) * 0.045
    mix = fft_bandpass(mix + air, 34.0, 3400.0, order=1.5)
    mix = temple_reverb(mix, rt60=1.8, wet=0.36, predelay_ms=24.0, bright=2600.0, seed=2700)
    looped = make_seamless_loop(mix, xfade_sec=xfade)
    write_wav("temple_ambient_theme", looped, peak_db=-3.0)


def main() -> None:
    print("=== Order 66: Cinema Audio Overhaul Synthesizer (v1.19.0) ===")
    # 1. Force Powers
    gen_force_push_charge()
    gen_force_push_release(1)
    gen_force_push_release(2)
    gen_force_pull()
    gen_force_grab_loop()

    # 2. Footsteps (Round-Robin x3 each) & Movement / Ragdoll Impacts
    for v in (1, 2, 3):
        gen_footstep_trooper(v)
        gen_footstep_jedi(v)
    gen_dodge_roll()
    gen_vault_climb()
    gen_melee_bash(1)
    gen_melee_bash(2)

    # 3. Battlefront II Overheat, Active Cooling, Weapon Swap & Tactical Click
    gen_blaster_overheat()
    gen_blaster_cool_success()
    gen_blaster_super_cool()
    gen_blaster_cool_fail()
    gen_weapon_swap()
    gen_flashlight_click()

    # 4. World Atmosphere & Sparks
    gen_fire_crackle()
    gen_night_wind()
    gen_cable_spark()

    # 5. Orchestral Victory Stingers & Ambient Theme
    gen_victory_jedi()
    gen_victory_trooper()
    gen_temple_ambient_theme()
    print("=== [DONE] All 25 Cinema SFX WAVs synthesized! ===")


if __name__ == "__main__":
    main()
