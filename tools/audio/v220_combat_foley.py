"""Order 66: Fall of the Temple (v2.2.0) - Combat, Force & Foley synthesis library.

Imported by `generate_v220_audio_overhaul.py` (the single authoritative generator for every WAV built
here - see `audio_manifest.json`). Every function returns a float64 mono signal at 44.1 kHz; the caller
writes + masters it. All filtering is causal minimum-phase IIR (see `o66dsp.py`), no zero-phase masks.

Taste rails baked into every recipe (v2.2.0 Sound & Audio Audit):
  * Warm 150-600 Hz body, no harsh 2-6 kHz spikes, nothing sizzling at 10+ kHz.
  * Force = 3 layers: 28-60 Hz sub core + 2nd..5th harmonics (70-250 Hz, -6..-10 dB, missing-fundamental
    audibility on Quest 3/3S speakers) + brown-noise pressure (150-400 Hz). 28 Hz 4th-order min-phase HPF.
  * Weapon cooling = purely mechanical: noise-excited inharmonic steel latches (Q <= 3) + pneumatic vent
    hiss sweeping 3.2 -> 1.4 kHz + thermal ticks. ZERO sine rings, ZERO chimes.
  * Footsteps = 110-260 Hz modal heel + 450-900 Hz hollow plastoid shell (-10 dB) + 1-3 kHz grit (-24 dB),
    nothing above 4 kHz.
"""

from __future__ import annotations

import math

import numpy as np

import o66dsp as d
from o66dsp import SR, TAU

# ==============================================================================
# SMALL BUILDING BLOCKS
# ==============================================================================


def energy(x: np.ndarray) -> float:
    return float(np.sum(np.square(x))) + 1e-30


def level_to(x: np.ndarray, ref: np.ndarray, rel_db: float) -> np.ndarray:
    """Scale `x` so its energy sits `rel_db` relative to `ref`'s energy."""
    return x * math.sqrt(energy(ref) * 10 ** (rel_db / 10.0) / energy(x))


def place(buf: np.ndarray, sig: np.ndarray, t0: float, gain: float = 1.0, circular: bool = False, sr: int = SR) -> None:
    i0 = int(round(t0 * sr))
    n = len(buf)
    if circular:
        idx = (i0 + np.arange(len(sig))) % n
        np.add.at(buf, idx, sig * gain)
        return
    if i0 >= n:
        return
    m = min(len(sig), n - i0)
    buf[i0:i0 + m] += sig[:m] * gain


def burst(n_ms: float, rng: np.random.Generator, decay_ms: float | None = None, sr: int = SR, color: str = "white") -> np.ndarray:
    """Short noise excitation (raised-cosine attack, exponential decay)."""
    n = max(8, int(n_ms * 1e-3 * sr))
    x = rng.standard_normal(n) if color == "white" else d.pink(n, rng)
    tt = np.arange(n) / sr
    a = max(2, int(0.0004 * sr))
    env = np.exp(-tt / ((decay_ms or n_ms / 3.0) * 1e-3))
    env[:a] *= np.sin(np.linspace(0, math.pi / 2, a)) ** 2
    return x * env


def resonate(exc: np.ndarray, modes: list[tuple[float, float, float]], sr: int = SR, tail_s: float = 0.3) -> np.ndarray:
    """Parallel bank of band-pass resonators (freq, Q, gain) driven by `exc` (padded for ring-out)."""
    x = np.concatenate([exc, np.zeros(int(tail_s * sr))])
    out = np.zeros_like(x)
    for f, q, g in modes:
        out += g * d.sosfilt(d.bq_bandpass(f, q, sr), x, sr)
    return out


def klatt_res(f: float, bw: float, sr: int = SR) -> np.ndarray:
    """All-pole Klatt formant resonator (unity DC gain) as one SOS row."""
    T = 1.0 / sr
    C = -math.exp(-TAU * bw * T)
    B = 2.0 * math.exp(-math.pi * bw * T) * math.cos(TAU * f * T)
    A = 1.0 - B - C
    return np.array([[A, 0.0, 0.0, 1.0, -B, -C]])


def attack_env(t: np.ndarray, att: float) -> np.ndarray:
    return np.clip(t / max(att, 1e-6), 0.0, 1.0) ** 1.5


def seg_env(t: np.ndarray, t0: float, att: float, hold: float, rel: float) -> np.ndarray:
    """Raised-cosine attack -> hold -> raised-cosine release."""
    u = t - t0
    e = np.zeros_like(t)
    a = (u >= 0) & (u < att)
    e[a] = 0.5 - 0.5 * np.cos(math.pi * u[a] / att)
    h = (u >= att) & (u < att + hold)
    e[h] = 1.0
    r = (u >= att + hold) & (u < att + hold + rel)
    e[r] = 0.5 + 0.5 * np.cos(math.pi * (u[r] - att - hold) / rel)
    return e


def smooth_noise(n: int, rate_hz: float, rng: np.random.Generator, sr: int = SR, circular: bool = False) -> np.ndarray:
    """Slow random modulation signal (zero-mean, ~unit std)."""
    y = d.sosfilt(d.butter_lp(max(rate_hz, 0.5), 2, sr), rng.standard_normal(n), sr, circular=circular)
    return y / (np.std(y) + 1e-12)


# ==============================================================================
# 1. THREE-LAYER QUEST-AUDIBLE DEEP FORCE ENGINE
# ==============================================================================

HARM_DB = {2: -6.0, 3: -7.5, 4: -9.0, 5: -10.0}


def force_engine(t: np.ndarray, f0: np.ndarray, sub_env: np.ndarray, harm_env: np.ndarray, press_env: np.ndarray,
                 rng: np.random.Generator, press_db: float = -10.0, circular: bool = False,
                 press_band: tuple[float, float] = (150.0, 400.0), sr: int = SR) -> np.ndarray:
    n = len(t)
    ph = d.phase_from_freq(f0, sr)
    sub = np.sin(ph) * sub_env
    harm = np.zeros(n)
    for k, db in HARM_DB.items():
        fk = k * f0
        keep = np.clip((290.0 - fk) / 50.0, 0.0, 1.0)  # keep harmonics inside 70..~250 Hz
        harm += 10 ** (db / 20.0) * keep * np.sin(k * ph + 0.61 * k)
    harm *= harm_env
    core = sub + harm
    press = d.band_noise(n, press_band[0], press_band[1], rng, sr, order=4, color="brown", circular=circular) * press_env
    press = level_to(press, core, press_db) if energy(press) > 1e-20 else press
    mix = core + press
    mix = d.force_hpf(mix, sr, circular=circular)
    mix = d.sosfilt(d.butter_lp(620.0, 4, sr), mix, sr, circular=circular)
    return mix


def _exp_sweep(t: np.ndarray, f_a: float, f_b: float, tau: float) -> np.ndarray:
    return f_b + (f_a - f_b) * np.exp(-t / tau)


def force_push_charge() -> np.ndarray:
    rng = np.random.default_rng(220101)
    t = d.time_axis(1.35)
    u = t / 1.35
    f0 = 40.0 + 16.0 * u ** 1.4
    trem = 1.0 + 0.18 * np.sin(TAU * np.cumsum(5.0 + 7.0 * u) / SR)
    sub = (u ** 1.2) * trem * np.minimum(1.0, (1.35 - t) / 0.06)
    harm = (0.35 + 0.65 * u ** 1.6) * trem * np.minimum(1.0, (1.35 - t) / 0.06)
    press = (u ** 2.0) * (1.0 + 0.35 * smooth_noise(len(t), 9.0, rng))
    y = force_engine(t, f0, sub, harm, np.clip(press, 0, None), rng, press_db=-9.0)
    return d.fade(y, 30.0, 40.0)


def force_push_charge_loop() -> np.ndarray:
    """Seamless 2.0 s charging loop (all partials / modulations on the 0.5 Hz grid)."""
    T = 2.0
    rng = np.random.default_rng(220102)
    t = d.time_axis(T)
    f0 = np.full_like(t, 46.0)
    beat = 0.5 + 0.5 * np.cos(TAU * 0.5 * t)               # slow breathing
    trem = 1.0 + 0.20 * np.sin(TAU * 6.0 * t) + 0.08 * np.sin(TAU * 11.5 * t + 1.0)
    sub = (0.78 + 0.22 * beat) * trem
    harm = (0.70 + 0.30 * np.sin(TAU * 1.5 * t + 0.4)) * trem
    press = 0.6 + 0.4 * (0.5 + 0.5 * np.sin(TAU * 3.0 * t + 2.0))
    y = force_engine(t, f0, sub, harm, press, rng, press_db=-10.0, circular=True)
    # second slightly detuned sub voice (46.5 Hz -> 0.5 Hz beating, still periodic)
    y2 = force_engine(t, np.full_like(t, 46.5), 0.45 * trem, 0.35 * trem, 0.0 * t, rng, circular=True)
    return d.best_loop_rotation(y + y2)


def force_push_release(variant: int = 1) -> np.ndarray:
    rng = np.random.default_rng(220110 + variant * 7)
    dur = 1.25
    t = d.time_axis(dur)
    fa, fb, tau = (84.0, 43.0, 0.11) if variant == 1 else (76.0, 41.0, 0.14)
    f0 = _exp_sweep(t, fa, fb, tau)
    att = attack_env(t, 0.006 if variant == 1 else 0.009)
    sub = att * np.exp(-t / (0.34 if variant == 1 else 0.40))
    harm = att * np.exp(-t / (0.24 if variant == 1 else 0.30))
    # pressure wave: fast swell then long exhale
    press = attack_env(t, 0.03) * np.exp(-t / 0.28) + 0.25 * np.exp(-np.abs(t - 0.45) / 0.25)
    y = force_engine(t, f0, sub, harm, press, rng, press_db=-8.5)
    return d.fade(y, 0.5, 60.0)


def force_pull() -> np.ndarray:
    rng = np.random.default_rng(220120)
    dur = 0.84
    t = d.time_axis(dur)
    u = t / dur
    f0 = 41.0 + 19.0 * u ** 1.6
    swell = (0.20 + 0.80 * u ** 1.5) * (1.0 - np.clip((t - 0.74) / 0.10, 0, 1)) + 0.85 * np.exp(-np.maximum(0.0, t - 0.74) / 0.06) * (t >= 0.74)
    thump_f = np.where(t < 0.72, f0, 62.0 - 19.0 * np.clip((t - 0.72) / 0.1, 0, 1))
    press = (0.15 + 0.85 * u ** 1.4) * (1.0 + 0.28 * smooth_noise(len(t), 14.0, rng))
    y = force_engine(t, thump_f, swell, swell * 1.05, np.clip(press, 0, None), rng, press_db=-8.5)
    return d.fade(y, 8.0, 30.0)


def force_grab_loop() -> np.ndarray:
    """Seamless 2.4 s telekinetic hold (grid = 1/2.4 Hz)."""
    T = 2.4
    rng = np.random.default_rng(220130)
    t = d.time_axis(T)
    g = 1.0 / T
    f_a = 105 * g   # 43.75 Hz
    f_b = 106 * g   # 44.17 Hz (slow beating)
    trem = 1.0 + 0.16 * np.sin(TAU * 12 * g * t) + 0.07 * np.sin(TAU * 29 * g * t + 0.7)
    y = force_engine(t, np.full_like(t, f_a), 0.9 * trem, 0.85 * trem,
                     0.7 + 0.3 * np.sin(TAU * 3 * g * t), rng, press_db=-11.0, circular=True)
    y += force_engine(t, np.full_like(t, f_b), 0.5 * trem, 0.35 * trem, 0.0 * t, rng, circular=True)
    return d.best_loop_rotation(y)


def force_crush_build_loop() -> np.ndarray:
    """Seamless 2.2 s crushing pressure (grid = 1/2.2 Hz), dissonant 45/56 Hz grind."""
    T = 2.2
    rng = np.random.default_rng(220140)
    t = d.time_axis(T)
    g = 1.0 / T
    grind = 1.0 + 0.22 * np.sin(TAU * 7 * g * t) + 0.12 * np.sin(TAU * 17 * g * t + 1.3)
    y = force_engine(t, np.full_like(t, 100 * g), 0.9 * grind, 0.9 * grind,
                     0.8 + 0.2 * np.sin(TAU * 5 * g * t), rng, press_db=-9.0, circular=True)
    y += force_engine(t, np.full_like(t, 123 * g), 0.42 * grind, 0.5 * grind, 0.0 * t, rng, circular=True)
    # structural creak pressure: band 180-380 Hz noise pulses (periodic, circular)
    creak = d.band_noise(len(t), 180.0, 380.0, rng, SR, order=4, color="brown", circular=True)
    creak *= (0.5 + 0.5 * np.sin(TAU * 4 * g * t + 0.3)) ** 3
    y += level_to(creak, y, -16.0)
    y = d.sosfilt(d.butter_lp(620.0, 4), d.force_hpf(y, circular=True), circular=True)
    return d.best_loop_rotation(y)


def force_slam_boom() -> np.ndarray:
    rng = np.random.default_rng(220150)
    dur = 0.85
    t = d.time_axis(dur)
    f0 = _exp_sweep(t, 72.0, 40.0, 0.09)
    att = attack_env(t, 0.004)
    sub = att * np.exp(-t / 0.26)
    harm = att * np.exp(-t / 0.16) * 1.15
    press = attack_env(t, 0.012) * np.exp(-t / 0.12) + 0.2 * np.exp(-t / 0.4)
    y = force_engine(t, f0, sub, harm, press, rng, press_db=-7.5)
    return d.fade(y, 0.3, 50.0)


def force_tk_lock() -> np.ndarray:
    rng = np.random.default_rng(220160)
    dur = 0.105
    t = d.time_axis(dur)
    f0 = _exp_sweep(t, 78.0, 48.0, 0.032)
    env = np.sin(math.pi * np.clip(t / dur, 0, 1)) ** 1.1 * np.exp(-t / 0.055)
    y = force_engine(t, f0, env, env * 1.1, env, rng, press_db=-11.5)
    y = d.sosfilt(d.butter_lp(520.0, 4), y)
    return d.fade(y, 0.6, 12.0)


def force_whip_throw() -> np.ndarray:
    rng = np.random.default_rng(220170)
    dur = 0.32
    t = d.time_axis(dur)
    f0 = _exp_sweep(t, 104.0, 41.0, 0.07)
    env = attack_env(t, 0.015) * np.exp(-t / 0.12)
    press = attack_env(t, 0.03) * np.exp(-t / 0.10)
    y = force_engine(t, f0, env, env, press, rng, press_db=-8.0)
    return d.fade(y, 1.0, 30.0)


def force_precision_evade() -> np.ndarray:
    rng = np.random.default_rng(220180)
    dur = 0.34
    t = d.time_axis(dur)
    f0 = _exp_sweep(t, 96.0, 42.0, 0.09)
    env = attack_env(t, 0.03) * np.exp(-t / 0.14)
    press = attack_env(t, 0.05) * np.exp(-t / 0.12)
    y = force_engine(t, f0, env, env * 0.9, press, rng, press_db=-9.5)
    return d.fade(y, 2.0, 30.0)


def force_wall_splat() -> np.ndarray:
    rng = np.random.default_rng(220190)
    dur = 0.42
    t = d.time_axis(dur)
    f0 = _exp_sweep(t, 60.0, 41.0, 0.055)
    att = attack_env(t, 0.003)
    y = force_engine(t, f0, att * np.exp(-t / 0.15), att * np.exp(-t / 0.09) * 1.05,
                     att * np.exp(-t / 0.055), rng, press_db=-9.5)
    # body-into-marble crunch, kept below ~480 Hz (low-passed granular thuds)
    crunch = np.zeros_like(t)
    for _ in range(9):
        t0 = abs(rng.normal(0.012, 0.018))
        g = burst(rng.uniform(4, 9), rng)
        place(crunch, d.sosfilt(d.bq_bandpass(rng.uniform(145, 260), 2.0), g), t0, rng.uniform(0.4, 1.0))
    crunch = d.sosfilt(d.butter_lp(460.0, 4), crunch)
    y = y + level_to(crunch, y, -16.0)
    y = d.sosfilt(d.butter_lp(540.0, 4), d.force_hpf(y))
    return d.fade(y, 0.3, 30.0)


# ==============================================================================
# 2. DRY BATTLEFRONT-STYLE BLASTERS (no baked chamber comb / reverb)
# ==============================================================================


def _laser_sweep(t: np.ndarray, f_hi: float, f_lo: float, tau: float, rng: np.random.Generator,
                 decay: float, grit: float = 0.22) -> np.ndarray:
    f = _exp_sweep(t, f_hi, f_lo, tau)
    # tiny dispersive wobble so each shot is alive (not a sterile chirp)
    f = f * (1.0 + 0.012 * smooth_noise(len(t), 60.0, rng))
    ph = d.phase_from_freq(f)
    s = np.sin(ph)
    for k, a in ((2, 0.42), (3, 0.18)):
        s += a * np.clip((5000.0 - k * f) / 800.0, 0.0, 1.0) * np.sin(k * ph + 0.9 * k)
    g = d.band_noise(len(t), 300.0, 1600.0, rng, order=2)
    s = s * (1.0 + grit * g)
    return s * attack_env(t, 0.0015) * np.exp(-t / decay)


def _glue(x: np.ndarray, pct: float = 97.5, drive: float = 1.65) -> np.ndarray:
    """Gentle synthesis-stage tape glue against active percentile (tames single-sample spikes without crushing body)."""
    a = np.abs(x)
    act = a[a > (float(a.max()) * 0.03 + 1e-12)]
    ref = float(np.percentile(act, pct)) if len(act) > 16 else (float(a.max()) + 1e-12)
    return d.soft_sat(x / max(ref, 1e-9), drive)


def blaster_dc15s(variant: int) -> np.ndarray:
    P = {1: (1.000, 0.032, 1501), 2: (1.046, 0.027, 1502), 3: (0.957, 0.038, 1503)}[variant]
    pm, tau, seed = P
    rng = np.random.default_rng(220200 + seed)
    dur = 0.40
    t = d.time_axis(dur)
    n = len(t)
    # (1) 180 -> 95 Hz kick punch
    fk = _exp_sweep(t, 180.0 * pm, 95.0 * pm, 0.012)
    phk = d.phase_from_freq(fk)
    kick = (np.sin(phk) + 0.3 * np.sin(2 * phk)) * attack_env(t, 0.0006) * np.exp(-t / 0.048)
    # (2) receiver body modes 275 / 368 / 465 Hz (noise-excited, +8 dB body)
    jit = 1.0 + rng.uniform(-0.025, 0.025, 3)
    exc = burst(14.0, rng, 4.5)
    body = resonate(exc, [(275.0 * pm * jit[0], 4.0, 1.0), (368.0 * pm * jit[1], 4.5, 0.85), (465.0 * pm * jit[2], 4.0, 0.7)], tail_s=dur)[:n]
    body *= np.exp(-t / 0.075)
    # (3) iconic laser sweep 3.5 kHz -> 450 Hz
    laser = _laser_sweep(t, 3500.0 * pm, 450.0 * pm, tau, rng, decay=0.088)
    # (4) short muzzle blast noise
    blast = d.band_noise(n, 180.0, 1800.0, rng, order=2) * attack_env(t, 0.0005) * np.exp(-t / 0.014)
    mix = kick + level_to(body, kick, 2.5) + level_to(laser, kick, 1.2) + level_to(blast, kick, -8.0)
    mix = _glue(mix, pct=95.5, drive=2.0)
    mix = d.sosfilt(d.sos_cat(d.butter_lp(4800.0, 4), d.butter_hp(50.0, 2), d.bq_peak(320.0, 2.5, 0.9)), mix)
    return d.fade(mix, 0.2, 40.0)


def blaster_dc17(variant: int) -> np.ndarray:
    pm, tau, seed = {1: (0.990, 0.024, 1701), 2: (1.024, 0.021, 1702)}[variant]
    rng = np.random.default_rng(220300 + seed)
    dur = 0.30
    t = d.time_axis(dur)
    n = len(t)
    fk = _exp_sweep(t, 215.0 * pm, 72.0 * pm, 0.010)
    phk = d.phase_from_freq(fk)
    kick = (np.sin(phk) + 0.25 * np.sin(2 * phk)) * attack_env(t, 0.0006) * np.exp(-t / 0.038)
    exc = burst(10.0, rng, 3.5)
    body = resonate(exc, [(350.0 * pm, 4.0, 1.0), (505.0 * pm, 4.4, 0.85), (820.0 * pm, 3.5, 0.45)], tail_s=dur)[:n]
    body *= np.exp(-t / 0.055)
    laser = _laser_sweep(t, 4000.0 * pm, 550.0 * pm, tau, rng, decay=0.068, grit=0.18)
    blast = d.band_noise(n, 220.0, 2200.0, rng, order=2) * attack_env(t, 0.0005) * np.exp(-t / 0.011)
    mix = kick + level_to(body, kick, 2.5) + level_to(laser, kick, 1.5) + level_to(blast, kick, -8.5)
    mix = _glue(mix, pct=95.5, drive=2.0)
    # -4 dB shelf above 2 kHz, +3.5 dB punch @ 300 Hz, capped at 5.8 kHz
    mix = d.sosfilt(d.sos_cat(d.bq_highshelf(2000.0, -4.0, 0.8), d.bq_peak(300.0, 3.5, 0.95),
                              d.butter_lp(5800.0, 4), d.butter_hp(60.0, 2)), mix)
    return d.fade(mix, 0.2, 30.0)


def blaster_distant_pop() -> np.ndarray:
    """>35 m battlefield pop: 1.8 kHz low-passed, softened transient, short dull air tail."""
    rng = np.random.default_rng(220350)
    t = d.time_axis(0.55)
    base = blaster_dc15s(2)[: len(t)]
    base = np.concatenate([base, np.zeros(len(t) - len(base))]) if len(base) < len(t) else base
    air = d.band_noise(len(t), 150.0, 900.0, rng, color="pink") * np.exp(-t / 0.16) * attack_env(t, 0.02)
    y = base + level_to(air, base, -12.0)
    y = d.sosfilt(d.sos_cat(d.butter_lp(1800.0, 4), d.butter_hp(90.0, 2)), y)
    # distance smear: tiny 18 ms dull ground reflection
    y[int(0.018 * SR):] += 0.35 * y[: len(y) - int(0.018 * SR)]
    return d.fade(y, 2.0, 80.0)


def _shot_exciter(rng: np.random.Generator, dur: float = 0.07) -> np.ndarray:
    t = d.time_axis(dur)
    fk = _exp_sweep(t, 185.0, 98.0, 0.014)
    kick = np.sin(d.phase_from_freq(fk)) * attack_env(t, 0.001) * np.exp(-t / 0.04)
    body = resonate(burst(12.0, rng, 4.0), [(280.0, 3.5, 1.0), (410.0, 3.5, 0.8)], tail_s=dur)[: len(t)] * np.exp(-t / 0.05)
    laser = _laser_sweep(t, 2500.0, 380.0, 0.022, rng, decay=0.032)
    blast = d.band_noise(len(t), 150.0, 1200.0, rng) * np.exp(-t / 0.012)
    return kick + level_to(body, kick, 2.0) + level_to(laser, kick, -2.5) + level_to(blast, kick, -6.0)


def _tail(exc: np.ndarray, rng: np.random.Generator, dur: float, rt60: float, early: list[tuple[float, float]],
          damp_hz: float, lo_hz: float, predelay: float, modes: list[tuple[float, float, float]] | None = None) -> np.ndarray:
    """Wet-only reflection tail: early taps + exponentially decaying diffuse field (no dry signal)."""
    n = int(dur * SR)
    ir = np.zeros(n)
    for ms, g in early:
        i = int((predelay + ms * 1e-3) * SR)
        if i < n:
            ir[i] += g * (1.0 if rng.random() > 0.5 else -1.0)
    tt = np.arange(n) / SR
    diff = rng.standard_normal(n) * np.exp(-6.9078 * tt / rt60) * attack_env(np.maximum(tt - predelay, 0), 0.03)
    diff = d.sosfilt(d.sos_cat(d.butter_lp(damp_hz, 2), d.butter_hp(lo_hz, 2)), diff)
    ir += diff * 0.22
    if modes:
        ir += 0.35 * resonate(diff * 0.2, modes, tail_s=0.0)[:n]
    y = d.sosfilt(d.butter_lp(damp_hz * 1.2, 2), np.convolve(exc, ir)[:n])
    # frequency-dependent decay: highs die faster (extra moving dark shelf)
    y = y * attack_env(tt, 0.01)
    return d.fade(y, 0.0, dur * 250.0)


def blaster_tail_temple() -> np.ndarray:
    rng = np.random.default_rng(220360)
    early = [(0, 0.0), (17, 0.55), (29, 0.42), (41, 0.36), (58, 0.30), (77, 0.24), (103, 0.19), (131, 0.14)]
    return _tail(_shot_exciter(rng), rng, 1.4, 1.35, early, damp_hz=1900.0, lo_hz=70.0, predelay=0.012)


def blaster_tail_venator() -> np.ndarray:
    rng = np.random.default_rng(220370)
    early = [(3, 0.5), (6.5, -0.45), (9, 0.4), (12.5, -0.35), (17, 0.3), (23, -0.26), (31, 0.2), (44, -0.15)]
    modes = [(295.0, 5.5, 1.0), (485.0, 6.0, 0.8), (740.0, 6.0, 0.5), (1120.0, 5.5, 0.3)]
    return _tail(_shot_exciter(rng), rng, 0.9, 0.8, early, damp_hz=2800.0, lo_hz=100.0, predelay=0.004, modes=modes)


def blaster_tail_exterior() -> np.ndarray:
    rng = np.random.default_rng(220380)
    exc = _shot_exciter(rng)
    n = int(0.6 * SR)
    y = np.zeros(n)
    for ms, g, lp in ((78, 0.55, 2100.0), (186, 0.36, 1650.0), (322, 0.22, 1250.0), (455, 0.12, 950.0)):
        e = d.sosfilt(d.sos_cat(d.butter_lp(lp, 2), d.butter_hp(120.0, 2)), exc)
        place(y, e, ms * 1e-3, g)
    wash = d.band_noise(n, 150.0, 1100.0, rng, color="pink") * np.exp(-np.arange(n) / SR / 0.18) * 0.04
    wash *= attack_env(np.arange(n) / SR - 0.06, 0.05)
    y += level_to(wash, y, -14.0)
    return d.fade(y, 0.0, 90.0)


# ==============================================================================
# 3. PURELY MECHANICAL WEAPON COOLING (zero chimes, zero sine rings)
# ==============================================================================


def steel_latch(rng: np.random.Generator, body_hz: float = 240.0, metal: tuple[float, ...] = (1130.0, 1870.0, 2710.0),
                dur_ms: float = 9.0, weight: float = 1.0) -> np.ndarray:
    """Inharmonic noise-excited steel latch: broad (Q <= 3) resonances, no tonal ring."""
    exc = burst(dur_ms, rng, dur_ms / 3.5)
    modes = [(body_hz * rng.uniform(0.95, 1.05), 2.0, 1.0 * weight)]
    for i, f in enumerate(metal):
        modes.append((f * rng.uniform(0.96, 1.04), min(3.0, 2.2 + 0.3 * i), 0.55 / (1 + 0.45 * i)))
    modes.append((rng.uniform(520.0, 720.0), 2.5, 0.7))
    return resonate(exc, modes, tail_s=0.03)


def vent_hiss(dur: float, rng: np.random.Generator, f_start: float = 3200.0, f_end: float = 1400.0,
              att: float = 0.008, tau: float | None = None) -> np.ndarray:
    """Pressurised pneumatic release: swept 3.2 -> 1.4 kHz hiss + warm 180-580 Hz manifold air rush."""
    t = d.time_axis(dur)
    fc = f_end + (f_start - f_end) * np.exp(-t / (dur * 0.38))
    x = d.tv_bandpass(d.white(len(t), rng), fc, q=1.5)
    broad = d.band_noise(len(t), 600.0, 2200.0, rng, order=2, color="pink")
    manifold = d.band_noise(len(t), 180.0, 580.0, rng, order=2, color="brown")
    y = x * 0.55 + 0.35 * broad + 0.55 * manifold
    env = attack_env(t, att) * np.exp(-t / (tau or dur * 0.45)) * np.minimum(1.0, (dur - t) / 0.03)
    y = y * env * (1.0 + 0.18 * smooth_noise(len(t), 35.0, rng))
    return d.sosfilt(d.sos_cat(d.butter_lp(4000.0, 4), d.butter_hp(140.0, 2)), y)


def housing_thunk(rng: np.random.Generator, f: float = 150.0, tau: float = 0.03) -> np.ndarray:
    exc = burst(18.0, rng, 7.0, color="pink")
    y = resonate(exc, [(f, 2.2, 1.0), (f * 1.62, 2.5, 0.55), (f * 2.35, 2.4, 0.35)], tail_s=0.08)
    return y * np.exp(-np.arange(len(y)) / SR / tau)


def thermal_ticks(n: int, rng: np.random.Generator, t_from: float, t_to: float, count: int, gain: float = 0.25,
                  circular: bool = False) -> np.ndarray:
    out = np.zeros(n)
    ts = np.sort(rng.uniform(t_from, t_to, count))
    for i, t0 in enumerate(ts):
        tick = steel_latch(rng, body_hz=rng.uniform(620.0, 920.0), metal=(rng.uniform(1600, 2100), rng.uniform(2400, 3000)),
                           dur_ms=rng.uniform(1.8, 3.2), weight=0.8)
        place(out, tick, t0, gain * rng.uniform(0.5, 1.0) * (1.0 - 0.5 * i / max(1, count)), circular=circular)
    return out


def _finish_cool(y: np.ndarray) -> np.ndarray:
    y = d.sosfilt(d.sos_cat(d.butter_lp(4200.0, 4), d.bq_highshelf(2000.0, -3.5, 0.8),
                            d.butter_hp(70.0, 2), d.bq_peak(310.0, 3.5, 0.85)), y)
    return d.fade(y, 0.3, 25.0)


def blaster_overheat() -> np.ndarray:
    rng = np.random.default_rng(220400)
    n = int(0.96 * SR)
    y = np.zeros(n)
    place(y, steel_latch(rng, 210.0, (980.0, 1650.0, 2480.0), 12.0, 1.5), 0.004, 1.2)     # lockout bolt slam
    place(y, steel_latch(rng, 260.0, (1240.0, 2050.0), 7.0, 1.1), 0.019, 0.85)           # pawl seats
    place(y, housing_thunk(rng, 165.0, 0.05), 0.004, 1.4)
    hiss = vent_hiss(0.78, rng)
    place(y, hiss, 0.045, 0.80)
    y_lvl = y.copy()
    ticks = thermal_ticks(n, rng, 0.42, 0.92, 6, 0.22)
    y = y + level_to(ticks, y_lvl, -14.0)
    return _finish_cool(y)


def blaster_cool_success() -> np.ndarray:
    rng = np.random.default_rng(220410)
    n = int(0.38 * SR)
    y = np.zeros(n)
    place(y, steel_latch(rng, 250.0, (1180.0, 1930.0, 2760.0), 8.0, 1.2), 0.003, 1.15)
    place(y, steel_latch(rng, 300.0, (1320.0, 2210.0), 6.0, 1.0), 0.016, 0.95)         # click-clack
    place(y, housing_thunk(rng, 190.0, 0.035), 0.003, 1.1)
    hiss = vent_hiss(0.24, rng, 3200.0, 1400.0, 0.004, 0.07)
    place(y, hiss, 0.028, 0.72)
    return _finish_cool(y)


def blaster_super_cool() -> np.ndarray:
    rng = np.random.default_rng(220420)
    n = int(0.56 * SR)
    y = np.zeros(n)
    place(y, steel_latch(rng, 230.0, (1060.0, 1790.0, 2630.0), 10.0, 1.4), 0.003, 1.2)
    place(y, steel_latch(rng, 280.0, (1250.0, 2120.0), 7.0, 1.1), 0.015, 0.95)
    place(y, steel_latch(rng, 320.0, (1400.0, 2350.0), 5.0, 0.9), 0.030, 0.75)
    place(y, housing_thunk(rng, 175.0, 0.055), 0.003, 1.35)
    hiss = vent_hiss(0.44, rng, 3200.0, 1400.0, 0.006, 0.16)
    place(y, hiss, 0.036, 0.90)
    ticks = thermal_ticks(n, rng, 0.30, 0.52, 3, 0.18)
    y = y + level_to(ticks, y, -16.0)
    return _finish_cool(y)


def blaster_cool_fail() -> np.ndarray:
    rng = np.random.default_rng(220430)
    n = int(0.30 * SR)
    y = np.zeros(n)
    place(y, housing_thunk(rng, 125.0, 0.04), 0.003, 1.0)                                  # dull jammed clunk
    place(y, steel_latch(rng, 190.0, (760.0, 1350.0), 11.0, 1.4), 0.003, 0.8)
    place(y, housing_thunk(rng, 118.0, 0.035), 0.072, 0.8)                                 # second failed clunk
    place(y, steel_latch(rng, 180.0, (720.0, 1290.0), 10.0, 1.3), 0.072, 0.6)
    # gritty ratchet grains (pawl skipping)
    for i in range(7):
        g = steel_latch(rng, 300.0, (1150.0,), 2.0, 0.5)
        place(y, g, 0.11 + i * 0.017 + rng.uniform(-0.002, 0.002), 0.18 * (1 - i / 9))
    sput = vent_hiss(0.12, rng, 2400.0, 1400.0, 0.003, 0.03)
    place(y, sput, 0.15, 0.35)
    return _finish_cool(y)


def blaster_thermal_tick() -> np.ndarray:
    """Seamless 2.4 s post-overheat cooling tick loop (metal contracting): ticks wrap circularly, zero chime."""
    rng = np.random.default_rng(220440)
    n = int(2.4 * SR)
    y = np.zeros(n)
    # 10 evenly-staggered contracting-steel ticks (balanced weights, damped 8 ms mechanical click body)
    base_times = np.linspace(0.08, 2.28, 10) + rng.uniform(-0.05, 0.05, 10)
    for t0 in base_times:
        tick = steel_latch(rng, body_hz=rng.uniform(420.0, 680.0),
                           metal=(rng.uniform(1350, 1850), rng.uniform(2200, 2850)),
                           dur_ms=rng.uniform(5.5, 8.5), weight=1.0)
        tick = tick / (float(np.max(np.abs(tick))) + 1e-12)
        place(y, tick, float(t0 % 2.4), rng.uniform(0.75, 1.0), circular=True)
    # subtle warm thermal dissipation bed (filtered pink/brown air shimmer so loop has grounded presence)
    bed = d.band_noise(n, 260.0, 1900.0, rng, order=2, color="pink", circular=True)
    y = y + level_to(bed, y, -8.5)
    y = _glue(y, pct=98.5, drive=1.5)
    y = d.sosfilt(d.sos_cat(d.butter_lp(4000.0, 4), d.bq_highshelf(2200.0, -3.0, 0.8), d.butter_hp(160.0, 2)), y, circular=True)
    return d.best_loop_rotation(y)


# ==============================================================================
# 4. FOOTSTEPS, ARMOR & GRANULAR SHATTER
# ==============================================================================


def _step_layers(rng: np.random.Generator, heel: list[tuple[float, float]], shell: list[float] | None,
                 shell_db: float, grit_db: float, sub_db: float, scale: float = 1.0, exc_ms: float = 14.0) -> np.ndarray:
    """One foot contact: modal heel (Q 2-4) + hollow shell + sole grit + sub-thud."""
    exc = burst(exc_ms, rng, exc_ms / 3.0, color="pink")
    h = resonate(exc, [(f * scale, q, 1.0 / (1 + 0.25 * i)) for i, (f, q) in enumerate(heel)], tail_s=0.12)
    n = len(h)
    tt = np.arange(n) / SR
    h *= np.exp(-tt / 0.055)
    out = h.copy()
    if shell:
        exc2 = np.concatenate([np.zeros(int(0.0015 * SR)), burst(5.0, rng, 1.6)])
        s = resonate(exc2, [(f * scale * rng.uniform(0.97, 1.03), 5.0, 1.0 / (1 + 0.2 * i)) for i, f in enumerate(shell)], tail_s=0.1)
        s = np.pad(s, (0, max(0, n - len(s))))[:n] * np.exp(-tt / 0.03)
        out += level_to(s, h, shell_db)
    grit = d.band_noise(n, 1000.0, 3000.0, rng, order=4) * np.exp(-tt / 0.011) * attack_env(tt, 0.001)
    out += level_to(grit, h, grit_db)
    fsub = 68.0 * scale * rng.uniform(0.92, 1.08)
    sub = np.sin(TAU * fsub * tt + rng.uniform(0.0, TAU)) * attack_env(tt, 0.002) * np.exp(-tt / 0.028)
    out += level_to(sub, h, sub_db)
    return out


def _finish_step(y: np.ndarray, lp: float = 3400.0) -> np.ndarray:
    y = _glue(y, pct=96.0, drive=1.55)
    y = d.sosfilt(d.sos_cat(d.butter_lp(lp, 8), d.butter_hp(48.0, 2)), y)
    return d.trim_tail(d.fade(y, 0.2, 2.0), -60.0, min_s=0.12)


TROOPER_HEEL = [(150.0, 3.0), (205.0, 3.5), (252.0, 2.5)]
TROOPER_SHELL = [520.0, 690.0, 845.0]


def footstep_trooper(seed: int, kind: str = "full") -> np.ndarray:
    rng = np.random.default_rng(seed)
    sc = rng.uniform(0.90, 1.11)
    heel = [(f * rng.uniform(0.91, 1.09), q * rng.uniform(0.85, 1.15)) for f, q in TROOPER_HEEL]
    n = int(0.26 * SR)
    y = np.zeros(n)
    if kind in ("full", "heel"):
        place(y, _step_layers(rng, heel, TROOPER_SHELL, -10.0, -24.0, -12.0, sc), 0.003)
    if kind in ("full", "toe"):
        t_toe = 0.003 if kind == "toe" else rng.uniform(0.052, 0.070)
        toe_exc = rng.uniform(7.5, 12.0)
        toe = _step_layers(rng, [(f * rng.uniform(1.06, 1.18), q) for f, q in heel], TROOPER_SHELL, -8.5, -22.0, -16.0, sc * 1.04, exc_ms=toe_exc)
        place(y, toe, t_toe, 0.55 if kind == "full" else 1.0)
    return _finish_step(y)


def trooper_armor_rattle(seed: int) -> np.ndarray:
    """Subtle hollow plastoid armour clack: 4-5 small plate knocks across ~160 ms."""
    rng = np.random.default_rng(seed)
    n = int(0.32 * SR)
    y = np.zeros(n)
    k = int(rng.integers(4, 6))
    for i in range(k):
        exc = burst(rng.uniform(5.0, 9.0), rng, 2.5, color="pink")
        plates = [(rng.uniform(470, 560), 3.8, 1.0), (rng.uniform(700, 860), 4.0, 0.7), (rng.uniform(1050, 1400), 3.2, 0.35),
                  (rng.uniform(190, 260), 2.5, 0.65)]
        kn = resonate(exc, plates, tail_s=0.06)
        kn = kn / (float(np.max(np.abs(kn))) + 1e-12)
        place(y, kn, 0.004 + i * rng.uniform(0.026, 0.042), rng.uniform(0.68, 1.0) * (1 - 0.09 * i))
    y = _glue(y, pct=96.5, drive=1.8)
    return _finish_step(y, 3200.0)


def footstep_jedi(seed: int) -> np.ndarray:
    """Leather boot on temple marble: warm heel + soft scuff + faint stone tick (-22 dB)."""
    rng = np.random.default_rng(seed)
    sc = rng.uniform(0.95, 1.08)
    heel = [(f * rng.uniform(0.95, 1.05), q) for f, q in [(152.0, 2.5), (206.0, 3.0), (262.0, 2.5)]]
    n = int(0.24 * SR)
    y = np.zeros(n)
    place(y, _step_layers(rng, heel, [420.0, 580.0], -14.0, -22.0, -15.0, sc), 0.003)
    place(y, _step_layers(rng, [(f * 1.1, q) for f, q in heel], None, 0.0, -24.0, -18.0, sc, exc_ms=10.0),
          rng.uniform(0.055, 0.075), 0.5)
    tt = np.arange(n) / SR
    scuff = d.band_noise(n, 300.0, 900.0, rng, color="pink") * seg_env(tt, 0.01, 0.02, 0.02, 0.06)
    y += level_to(scuff, y, -16.0)
    return _finish_step(y, 3200.0)


def footstep_metal(seed: int) -> np.ndarray:
    """Boot on steel deck grating: heel + clearly audible grating modes (+20 dB vs v2.1)."""
    rng = np.random.default_rng(seed)
    sc = rng.uniform(0.92, 1.08)
    n = int(0.30 * SR)
    y = np.zeros(n)
    heel = [(145.0 * rng.uniform(0.95, 1.05), 3.0), (198.0 * rng.uniform(0.95, 1.05), 3.0)]
    place(y, _step_layers(rng, heel, None, 0.0, -22.0, -12.0, sc), 0.003)
    grate_f = np.array([480.0, 735.0, 1150.0, 1620.0, 2290.0]) * sc * rng.uniform(0.94, 1.06, 5)
    exc = burst(6.0, rng, 2.0)
    grate = resonate(exc, [(f, rng.uniform(9, 16), 1.0 / (1 + 0.35 * i)) for i, f in enumerate(grate_f)], tail_s=0.25)
    tt = np.arange(len(grate)) / SR
    grate *= np.exp(-tt / rng.uniform(0.06, 0.09))
    grate2 = resonate(burst(4.0, rng, 1.5), [(f * 1.013, 12.0, 0.6 / (1 + 0.4 * i)) for i, f in enumerate(grate_f)], tail_s=0.2)
    gmix = np.zeros(n)
    place(gmix, grate, 0.004)
    place(gmix, grate2, rng.uniform(0.05, 0.07), 0.5)
    y += level_to(gmix, y, -5.0)
    return _finish_step(y, 3800.0)


def footstep_carpet(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    sc = 0.91 if (seed % 2 == 1) else 1.09
    n = int(0.22 * SR)
    y = np.zeros(n)
    heel = [(168.0 * rng.uniform(0.92, 1.08), 2.1), (232.0 * rng.uniform(0.92, 1.08), 2.3), (305.0 * rng.uniform(0.92, 1.08), 2.0)]
    place(y, _step_layers(rng, heel, None, 0.0, -28.0, -15.5, sc, exc_ms=rng.uniform(16.0, 24.0)), 0.004)
    tt = np.arange(n) / SR
    brush = d.band_noise(n, 280.0, 1150.0, rng, color="pink") * seg_env(tt, 0.004, rng.uniform(0.018, 0.032), 0.02, 0.07)
    y += level_to(brush, y, -10.5)
    return _finish_step(y, 2200.0)


def robe_fabric_whoosh(seed: int) -> np.ndarray:
    """Warm woven-wool robe sweep 140-900 Hz with soft flutter."""
    rng = np.random.default_rng(seed)
    dur = rng.uniform(0.42, 0.52)
    t = d.time_axis(dur)
    n = len(t)
    peak = rng.uniform(0.38, 0.5) * dur
    env = np.exp(-0.5 * ((t - peak) / (dur * 0.22)) ** 2)
    fc = 260.0 + 380.0 * env
    body = d.tv_bandpass(d.pink(n, rng), fc, q=0.9)
    flutter = 1.0 + 0.28 * np.sin(TAU * np.cumsum(rng.uniform(16, 22) + 4 * smooth_noise(n, 3.0, rng)) / SR)
    wool = d.band_noise(n, 140.0, 900.0, rng, color="brown")
    y = (body + 0.6 * wool) * env * flutter
    rustle = d.band_noise(n, 700.0, 1600.0, rng, color="pink") * env ** 2
    y += level_to(rustle, y, -18.0)
    y = d.sosfilt(d.sos_cat(d.butter_lp(1100.0, 4), d.butter_hp(120.0, 2)), y)
    return d.fade(y, 10.0, 30.0)


def armor_impact(seed: int) -> np.ndarray:
    """Plastoid crack (0.4-2.5 kHz) + warm 220-450 Hz shell thump + 40 ms plasma sizzle + 90-150 Hz body."""
    rng = np.random.default_rng(seed)
    dur = 0.30
    t = d.time_axis(dur)
    n = len(t)
    fb = _exp_sweep(t, 155.0 * rng.uniform(0.95, 1.05), 92.0 * rng.uniform(0.95, 1.05), 0.03)
    body = np.sin(d.phase_from_freq(fb)) * attack_env(t, 0.001) * np.exp(-t / 0.065)
    shell = resonate(burst(14.0, rng, 5.0, color="pink"),
                     [(rng.uniform(230, 290), 2.8, 1.0), (rng.uniform(370, 440), 3.0, 0.85)], tail_s=dur)[:n] * np.exp(-t / 0.06)
    exc = burst(6.0, rng, 2.2)
    crack = resonate(exc, [(rng.uniform(560, 680), 4.0, 1.0), (rng.uniform(900, 1050), 4.0, 0.8),
                           (rng.uniform(1350, 1600), 3.5, 0.6), (rng.uniform(1950, 2350), 3.0, 0.4)], tail_s=dur)[:n]
    crack += 0.45 * d.band_noise(n, 400.0, 2400.0, rng, order=2) * np.exp(-t / 0.010)
    sparse = (rng.random(n) < 0.025) * rng.standard_normal(n)
    sizzle = d.sosfilt(d.butter_bp(1400.0, 4000.0, 2), sparse + 0.35 * rng.standard_normal(n)) * seg_env(t, 0.002, 0.004, 0.024, 0.024)
    y = body + level_to(shell, body, 2.0) + level_to(crack, body, 0.5) + level_to(sizzle, body, -10.5)
    y = _glue(y, pct=95.0, drive=2.2)
    y = d.sosfilt(d.sos_cat(d.butter_lp(4800.0, 4), d.butter_hp(60.0, 2)), y)
    return d.fade(y, 0.2, 30.0)


def prop_shatter(seed: int) -> np.ndarray:
    """Granular debris: low impact + 20-40 shards (0.5-5 kHz resonant grains, warm-weighted)."""
    rng = np.random.default_rng(seed)
    dur = 0.62
    t = d.time_axis(dur)
    n = len(t)
    fb = _exp_sweep(t, 190.0 * rng.uniform(0.9, 1.1), 85.0, 0.028)
    y = np.sin(d.phase_from_freq(fb)) * attack_env(t, 0.001) * np.exp(-t / 0.055)
    crack = d.band_noise(n, 280.0, 2600.0, rng, order=2) * np.exp(-t / 0.018) * attack_env(t, 0.0008)
    y = y + level_to(crack, y, 0.0)
    shards = np.zeros(n)
    k = int(rng.integers(24, 38))
    for i in range(k):
        t0 = 0.004 + rng.exponential(0.09) + (0.18 * rng.random() if rng.random() < 0.25 else 0.0)
        f = math.exp(rng.uniform(math.log(500.0), math.log(4800.0)))
        f = 500.0 + (f - 500.0) * 0.72
        g = resonate(burst(rng.uniform(2.5, 7.0), rng, 2.0), [(f, rng.uniform(3.0, 5.5), 1.0), (f * rng.uniform(1.4, 1.9), 3.8, 0.4)], tail_s=0.045)
        g = g / (float(np.max(np.abs(g))) + 1e-12)
        amp = rng.uniform(0.4, 1.0) * math.exp(-t0 / 0.25) * (1.0 if f < 2500 else 0.6)
        place(shards, g, t0, amp)
    y = y + level_to(shards, y, 1.5)
    y = _glue(y, pct=95.0, drive=2.2)
    y = d.sosfilt(d.sos_cat(d.butter_lp(5200.0, 4), d.bq_highshelf(2800.0, -3.0), d.butter_hp(55.0, 2)), y)
    return d.fade(y, 0.2, 60.0)


# ==============================================================================
# 5. CLONE VOICES: COMMS, PAIN & DEATH (glottal source + formants + aspiration)
# ==============================================================================

VOWELS = {
    "a": (730.0, 1090.0, 2440.0), "e": (530.0, 1840.0, 2480.0), "i": (300.0, 2200.0, 2900.0),
    "o": (570.0, 840.0, 2410.0), "u": (330.0, 880.0, 2240.0), "uh": (640.0, 1190.0, 2390.0),
    "er": (490.0, 1350.0, 1690.0), "ae": (660.0, 1720.0, 2410.0),
}
BWS = (80.0, 100.0, 150.0)
PLOSIVE_BAND = {"p": (500.0, 1400.0), "b": (400.0, 1200.0), "t": (2200.0, 3800.0), "d": (1800.0, 3200.0),
                "k": (1300.0, 2600.0), "g": (1100.0, 2300.0)}
FRIC_BAND = {"s": (3000.0, 6500.0), "sh": (1900.0, 3600.0), "f": (1200.0, 4500.0), "h": (500.0, 2500.0), "th": (1400.0, 5000.0)}


def glottal_source(f0: np.ndarray, rng: np.random.Generator, open_q: float = 0.6, jitter: float = 0.012,
                   shimmer: float = 0.07, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    n = len(f0)
    f = f0 * (1.0 + jitter * smooth_noise(n, 30.0, rng, sr))
    ph = np.cumsum(f) / sr
    frac = ph % 1.0
    tp = open_q * 0.66
    tn = open_q * 0.34
    flow = np.where(frac < tp, 0.5 - 0.5 * np.cos(math.pi * frac / tp),
                    np.where(frac < tp + tn, np.cos(0.5 * math.pi * (frac - tp) / tn), 0.0))
    dflow = np.diff(flow, prepend=0.0) * sr / np.maximum(f, 30.0)
    amp = 1.0 + shimmer * smooth_noise(n, 25.0, rng, sr)
    return dflow * amp, flow


def vowel_filter(x: np.ndarray, vowel: str, shift: float = 1.0) -> np.ndarray:
    F = VOWELS[vowel]
    sos = d.sos_cat(*[klatt_res(f * shift, bw) for f, bw in zip(F, BWS)], d.bq_peak(170.0, 5.0, 1.0))
    return d.sosfilt(sos, x)


def render_syllable(rng: np.random.Generator, onset: str | None, vowel: str, dur: float, f0a: float, f0b: float,
                    breath: float = 0.16, open_q: float = 0.58, coda: str | None = None, energy_gain: float = 1.0) -> np.ndarray:
    parts = []
    # --- onset consonant
    if onset in PLOSIVE_BAND:
        closure = np.zeros(int(0.028 * SR))
        if onset in ("b", "d", "g"):  # voice bar during closure
            vb, _ = glottal_source(np.full(len(closure), f0a), rng)
            closure = d.sosfilt(d.butter_lp(300.0, 2), vb) * 0.15
        lo, hi = PLOSIVE_BAND[onset]
        b = d.sosfilt(d.butter_bp(lo, hi, 2), burst(12.0, rng, 4.0)) * (1.2 if onset in "ptk" else 0.6)
        asp_n = int((0.035 if onset in "ptk" else 0.012) * SR)
        asp = vowel_filter(rng.standard_normal(asp_n), vowel) * 0.12 * np.linspace(1.0, 0.4, asp_n)
        parts += [closure, b, asp]
    elif onset in FRIC_BAND:
        lo, hi = FRIC_BAND[onset]
        m = int((0.085 if onset != "h" else 0.05) * SR)
        fr = d.sosfilt(d.butter_bp(lo, hi, 2), rng.standard_normal(m)) * seg_env(np.arange(m) / SR, 0.0, 0.02, m / SR - 0.045, 0.025)
        parts.append(fr * (0.35 if onset in ("s", "sh") else 0.2))
    elif onset in ("m", "n"):
        m = int(0.05 * SR)
        src, _ = glottal_source(np.full(m, f0a), rng)
        nas = d.sosfilt(d.sos_cat(klatt_res(260.0, 90.0), klatt_res(1100.0 if onset == "m" else 1500.0, 250.0)), src)
        parts.append(nas * 0.5 * seg_env(np.arange(m) / SR, 0.0, 0.012, 0.03, 0.008))
    elif onset in ("r", "l", "w", "y", "j"):
        g = {"r": "er", "l": "o", "w": "u", "y": "i", "j": "i"}[onset]
        m = int(0.045 * SR)
        src, _ = glottal_source(np.full(m, f0a), rng)
        if onset == "j":
            fr = d.sosfilt(d.butter_bp(1900.0, 3400.0, 2), rng.standard_normal(m)) * 0.25
            parts.append(fr * seg_env(np.arange(m) / SR, 0.0, 0.01, 0.02, 0.015))
        parts.append(vowel_filter(src, g) * 0.5 * seg_env(np.arange(m) / SR, 0.0, 0.01, 0.025, 0.01))
    # --- voiced nucleus
    m = int(dur * SR)
    tt = np.arange(m) / SR
    f0 = f0a + (f0b - f0a) * (tt / max(dur, 1e-3)) ** 0.9
    src, flow = glottal_source(f0, rng, open_q)
    asp = d.sosfilt(d.butter_bp(450.0, 3200.0, 2), rng.standard_normal(m)) * (0.35 + flow) * breath
    v = vowel_filter(src + asp * 4.0, vowel)
    v *= seg_env(tt, 0.0, min(0.025, dur * 0.3), max(0.0, dur - 0.065), min(0.04, dur * 0.4))
    parts.append(v * energy_gain)
    # --- coda
    if coda in PLOSIVE_BAND:
        parts.append(np.zeros(int(0.03 * SR)))
        lo, hi = PLOSIVE_BAND[coda]
        parts.append(d.sosfilt(d.butter_bp(lo, hi, 2), burst(10.0, rng, 3.0)) * 0.55)
    elif coda in FRIC_BAND:
        lo, hi = FRIC_BAND[coda]
        mm = int(0.07 * SR)
        parts.append(d.sosfilt(d.butter_bp(lo, hi, 2), rng.standard_normal(mm)) * 0.25 * seg_env(np.arange(mm) / SR, 0, 0.015, 0.03, 0.025))
    elif coda in ("m", "n"):
        mm = int(0.06 * SR)
        src2, _ = glottal_source(np.full(mm, f0b), rng)
        parts.append(d.sosfilt(klatt_res(250.0, 90.0), src2) * 0.4 * seg_env(np.arange(mm) / SR, 0, 0.01, 0.03, 0.02))
    return np.concatenate([p for p in parts if len(p)])


def render_line(syllables: list[tuple], rng: np.random.Generator, f0_base: float = 108.0, gap: float = 0.0,
                breath: float = 0.16, open_q: float = 0.58) -> np.ndarray:
    """syllables: (onset, vowel, dur_s, stress 0/1/2, coda). Pitch declines across the phrase."""
    segs = []
    N = len(syllables)
    for i, (on, vw, du, st, co) in enumerate(syllables):
        decl = 1.0 - 0.10 * i / max(1, N - 1)
        f_a = f0_base * decl * (1.0 + 0.07 * st)
        f_b = f0_base * decl * (1.0 + 0.03 * st) * (0.93 if i == N - 1 else 0.99)
        s = render_syllable(rng, on, vw, du, f_a, f_b, breath, open_q, co, 1.0 + 0.25 * st)
        segs.append(s)
        if gap > 0 and (i + 1) < N:
            segs.append(np.zeros(int(gap * SR)))
    # overlap-add with short crossfades (coarticulation)
    xf = int(0.012 * SR)
    out = segs[0]
    for s in segs[1:]:
        if len(out) > xf and len(s) > xf:
            r = np.linspace(0, 1, xf)
            mid = out[-xf:] * (1 - r) + s[:xf] * r
            out = np.concatenate([out[:-xf], mid, s[xf:]])
        else:
            out = np.concatenate([out, s])
    return out


def helmet_comm(x: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """320-3400 Hz helmet comm chain + warm saturation + radio squelch clicks + faint carrier hiss."""
    lead = int(0.045 * SR)
    tail = int(0.11 * SR)
    v = np.concatenate([np.zeros(lead), x / (np.max(np.abs(x)) + 1e-9), np.zeros(tail)])
    n = len(v)
    v = d.sosfilt(d.sos_cat(d.butter_bp(320.0, 3400.0, 4), d.bq_peak(850.0, 2.5, 0.9), d.bq_peak(2600.0, -2.0, 1.0)), v)
    v = d.soft_sat(v / (np.max(np.abs(v)) + 1e-9) * 1.25, 1.7)
    floor = d.band_noise(n, 400.0, 3000.0, rng, order=2, color="pink") * 0.012
    floor *= seg_env(np.arange(n) / SR, 0.008, 0.01, n / SR - 0.1, 0.05)
    v += floor
    # PTT open click + squelch burst at the end
    click = d.sosfilt(d.butter_bp(700.0, 3000.0, 2), burst(3.0, rng, 0.8)) * 0.9
    place(v, click, 0.004)
    sq_n = int(0.075 * SR)
    sq = d.sosfilt(d.butter_bp(800.0, 3200.0, 2), rng.standard_normal(sq_n)) * np.exp(-np.arange(sq_n) / SR / 0.025) * 0.35
    place(v, sq, (n - tail) / SR + 0.012)
    place(v, click * 0.6, (n - tail) / SR + 0.010)
    v = d.sosfilt(d.sos_cat(d.butter_bp(300.0, 3500.0, 2)), v)
    return d.fade(v, 0.3, 12.0)


COMM_LINES = {
    "clone_comm_spotted": ([("k", "o", 0.09, 0, "n"), ("t", "ae", 0.16, 2, "k"), ("j", "e", 0.12, 1, None), ("d", "i", 0.15, 0, None)], 112.0),
    "clone_comm_grenade": ([("g", "er", 0.09, 1, None), ("n", "e", 0.17, 2, "d"), ("m", "u", 0.18, 1, None)], 115.0),
    "clone_comm_overheat": ([("h", "a", 0.10, 1, None), ("t", "o", 0.08, 0, None), ("h", "i", 0.16, 2, "t"), ("d", "uh", 0.09, 0, None)], 108.0),
    "clone_comm_kill": ([("t", "a", 0.12, 2, None), ("g", "e", 0.07, 0, "t"), ("d", "a", 0.19, 1, "n")], 104.0),
    "clone_comm_flank": ([("f", "ae", 0.14, 2, "k"), ("h", "i", 0.08, 0, "m"), ("g", "o", 0.12, 1, None), ("l", "e", 0.12, 1, "f")], 112.0),
    "clone_comm_down": ([("m", "ae", 0.15, 1, "n"), ("d", "a", 0.22, 2, "n")], 106.0),
    "clone_comm_breach": ([("b", "i", 0.16, 2, "sh"), ("i", "i", 0.08, 0, "n"), ("n", "o", 0.12, 1, None)], 110.0),
    "clone_comm_retreat": ([("f", "o", 0.12, 1, None), ("b", "ae", 0.16, 2, "k"), ("f", "o", 0.10, 0, "l"), ("b", "ae", 0.16, 1, "k")], 113.0),
}


def clone_comm(name: str) -> np.ndarray:
    sy, f0 = COMM_LINES[name]
    rng = np.random.default_rng(220500 + sum(map(ord, name)))
    sy = [(None if on == "i" else on, vw, du, st, co) for on, vw, du, st, co in sy]
    line = render_line(sy, rng, f0, gap=0.012, breath=0.15, open_q=0.55)
    return helmet_comm(line, rng)


def _helmet_muffle(x: np.ndarray) -> np.ndarray:
    return d.sosfilt(d.sos_cat(d.butter_lp(3000.0, 4), d.butter_hp(85.0, 2), d.bq_peak(160.0, 4.0, 0.9),
                               d.bq_peak(900.0, 2.5, 1.0)), x)


def _grunt(rng: np.random.Generator, dur: float, f_start: float, f_peak: float, f_end: float, vowel: str,
           breath: float, fry_s: float = 0.0) -> np.ndarray:
    n = int(dur * SR)
    tt = np.arange(n) / SR
    u = tt / dur
    f0 = np.where(u < 0.22, f_start + (f_peak - f_start) * np.maximum(0.0, u / 0.22) ** 0.7,
                  f_peak + (f_end - f_peak) * np.maximum(0.0, (u - 0.22) / 0.78) ** 1.2)
    src, flow = glottal_source(f0, rng, open_q=0.5, jitter=0.03, shimmer=0.14)
    asp = d.sosfilt(d.butter_bp(350.0, 2800.0, 2), rng.standard_normal(n)) * (0.4 + flow)
    v = vowel_filter(src + asp * breath * 5.0, vowel, shift=rng.uniform(0.96, 1.04))
    env = seg_env(tt, 0.0, 0.018, dur * 0.45, dur * 0.5) * (1.0 + 0.15 * smooth_noise(n, 12.0, rng))
    v *= env
    # glottal-stop onset (peak-normalised so it never towers over the voiced body)
    gburst = d.sosfilt(d.butter_bp(300.0, 1500.0, 2), burst(4.0, rng, 1.0))
    gburst = gburst / (float(np.max(np.abs(gburst))) + 1e-12)
    place(v, gburst * 0.32 * np.max(np.abs(v)), 0.0)
    if fry_s > 0:
        m = int(fry_s * SR)
        fry_f = 52.0 * (1.0 + 0.18 * smooth_noise(m, 20.0, rng))
        fs, _ = glottal_source(fry_f, rng, open_q=0.3, jitter=0.15, shimmer=0.3)
        fry = vowel_filter(fs, "uh") * seg_env(np.arange(m) / SR, 0, 0.03, fry_s * 0.5, fry_s * 0.45) * 0.55 * np.max(np.abs(v))
        v = np.concatenate([v[: -int(0.03 * SR)], fry])
    # breathy exhale tail
    ex_n = int(0.16 * SR)
    ex = d.sosfilt(d.butter_bp(400.0, 2000.0, 2), rng.standard_normal(ex_n)) * seg_env(np.arange(ex_n) / SR, 0, 0.03, 0.03, 0.1)
    out = np.concatenate([v, np.zeros(ex_n // 2)])
    place(out, ex * 0.15 * np.max(np.abs(v)), len(v) / SR - 0.05)
    out = _helmet_muffle(out)
    out = _glue(out, pct=92.5, drive=2.05)
    out = d.sosfilt(d.sos_cat(d.butter_lp(3100.0, 4), d.butter_hp(85.0, 2)), out)
    return d.fade(out, 0.3, 20.0)


def clone_pain(variant: int) -> np.ndarray:
    rng = np.random.default_rng(220600 + variant)
    P = {1: (0.22, 108.0, 140.0, 102.0, "uh"), 2: (0.19, 115.0, 148.0, 106.0, "a"), 3: (0.27, 102.0, 132.0, 95.0, "ae")}[variant]
    return _grunt(rng, P[0], P[1], P[2], P[3], P[4], breath=0.22)


def clone_death(variant: int) -> np.ndarray:
    rng = np.random.default_rng(220650 + variant)
    P = {1: (0.44, 114.0, 138.0, 78.0, "a", 0.14), 2: (0.50, 108.0, 130.0, 74.0, "uh", 0.18)}[variant]
    return _grunt(rng, P[0], P[1], P[2], P[3], P[4], breath=0.28, fry_s=P[5])
