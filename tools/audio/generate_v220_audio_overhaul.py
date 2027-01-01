"""Order 66: Fall of the Temple (v2.2.0) - DSP Audio Synthesis & Mastering Overhaul (Phase 1B).

The single authoritative generator (see `audio_manifest.json`) for every WAV rebuilt or added in v2.2.0:

  S1  Bright-outlier taming on frozen source masters (minimum-phase biquads only, no FFT masks):
        saber_burn_sizzle, saber_ignite*, saber_retract*, blaster_deflect*, kyber_select_*, saber_clash_1..4
  S2  Lightsaber hums: rich projector-motor + vacuum-tube buzz loops (saber_hum, _deep, _bright) and a
        repaired, warm crackling saber_hum_unstable loop.
  S3  3-layer Quest-audible deep Force (all force_* + new force_push_charge_loop), dry Battlefront-style
        blasters (DC-15S x3 / DC-17 x2), purely mechanical cooling, 501st footsteps / armour / shatter,
        breathy chest-resonant clone comms / pain / death.
  S5  Dojo (remote charge, 6 s bronze gong, beacon loop), 48 kHz stereo ambience beds, night wind,
        44.1 kHz stereo adaptive score stems, Venator reactor / hull, blaster tails, distant pop.

Run with Blender 5.3's bundled Python (NumPy only):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_v220_audio_overhaul.py
  ... --only force_grab_loop saber_hum          # subset
  ... --list                                     # print owned WAVs
Then master: tools/audio/normalize_audio_loudness.py (or run everything via tools/audio/build_audio.py).
"""

from __future__ import annotations

import argparse
import importlib
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import o66dsp as d  # noqa: E402
import v220_combat_foley as cf  # noqa: E402
from o66dsp import SR, SR48, TAU  # noqa: E402

REPO_ROOT = HERE.parents[1]
OUT_DIR = Path(os.environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")
SOURCE_STEMS = HERE / "source_stems"

# ==============================================================================
# S1 - MINIMUM-PHASE EQ ON FROZEN SOURCE MASTERS
# ==============================================================================


def _src(name: str) -> np.ndarray:
    x, sr = d.read_wav(SOURCE_STEMS / f"{name}.wav")
    assert sr == SR, f"{name}: expected {SR} Hz source"
    return d.to_mono(x)


_KYBER_CACHE: dict[str, np.ndarray] = {}


def _kyber_raw(name: str) -> np.ndarray:
    """Renders generate_kyber_crystal_sfx.py into a private stage seeded with the frozen ignite/hum masters."""
    if not _KYBER_CACHE:
        with tempfile.TemporaryDirectory(prefix="o66_kyber_") as tmp:
            for f in ("saber_ignite.wav", "saber_hum.wav"):
                shutil.copy2(SOURCE_STEMS / f, Path(tmp) / f)
            env = dict(os.environ, ORDER66_AUDIO_OUT=tmp)
            subprocess.run([sys.executable, str(HERE / "generate_kyber_crystal_sfx.py")], env=env, check=True,
                           capture_output=True)
            for p in Path(tmp).glob("*.wav"):
                if p.stem.startswith("kyber_select_") or p.stem == "saber_burn_sizzle":
                    _KYBER_CACHE[p.stem] = d.to_mono(d.read_wav(p)[0])
    return _KYBER_CACHE[name]


def _onset(x: np.ndarray, thresh_db: float = -30.0) -> int:
    a = np.abs(x)
    idx = np.nonzero(a > a.max() * 10 ** (thresh_db / 20))[0]
    return int(idx[0]) if len(idx) else 0


def _thoom(n: int, f_a: float, f_b: float, att: float, tau: float) -> np.ndarray:
    t = np.arange(n) / SR
    f = f_b + (f_a - f_b) * np.exp(-t / (tau * 0.6)) if f_a > f_b else f_a + (f_b - f_a) * (1 - np.exp(-t / (tau * 0.6)))
    ph = d.phase_from_freq(f)
    y = np.sin(ph) + 0.45 * np.sin(2 * ph + 0.5) + 0.25 * np.sin(3 * ph + 1.1)   # Quest-audible harmonics
    return y * cf.attack_env(t, att) * np.exp(-t / tau)


def saber_ignite_eq(name: str) -> np.ndarray:
    x = _src(name)
    y = d.sosfilt(d.sos_cat(d.bq_highshelf(2400.0, -6.5, 0.8), d.bq_peak(280.0, 3.0, 0.9), d.butter_lp(7500.0, 2)), x)
    i0 = _onset(x)
    th = np.zeros(len(y))
    tail = _thoom(len(y) - i0, 50.0, 70.0, 0.03, 0.42)
    th[i0:] = tail
    th = d.force_hpf(th)
    y = y + cf.level_to(th, y, -6.5)
    return d.fade(y, 0.5, 20.0)


def saber_retract_eq(name: str) -> np.ndarray:
    x = _src(name)
    y = d.sosfilt(d.sos_cat(d.bq_highshelf(2400.0, -6.5, 0.8), d.bq_peak(280.0, 3.0, 0.9), d.butter_lp(7500.0, 2)), x)
    i0 = _onset(x)
    th = np.zeros(len(y))
    th[i0:] = _thoom(len(y) - i0, 70.0, 50.0, 0.02, 0.36)
    th = d.force_hpf(th)
    y = y + cf.level_to(th, y, -7.0)
    return d.fade(y, 0.5, 20.0)


def blaster_deflect_eq(name: str) -> np.ndarray:
    x = _src(name)
    return d.sosfilt(d.sos_cat(d.bq_peak(3200.0, -5.5, 0.9), d.bq_highshelf(2600.0, -3.0, 0.8),
                               d.bq_peak(260.0, 4.5, 0.9), d.butter_lp(7200.0, 2)), x)


def kyber_eq(name: str) -> np.ndarray:
    return d.sosfilt(d.sos_cat(d.bq_highshelf(2200.0, -5.5, 0.8), d.bq_peak(320.0, 2.0, 0.9)), _kyber_raw(name))


def saber_scrape_loop_eq() -> np.ndarray:
    """Warm-EQ frozen saber_scrape_loop circularly (kills 4.3 kHz / 7% >10 kHz sizzle, keeps seamless loop)."""
    x = _src("saber_scrape_loop")
    y = d.sosfilt(d.sos_cat(d.butter_lp(5200.0, 4), d.bq_highshelf(2400.0, -5.5, 0.8),
                            d.bq_peak(320.0, 4.5, 0.9)), x, circular=True)
    return d.best_loop_rotation(y)


def saber_burn_sizzle() -> np.ndarray:
    x = _kyber_raw("saber_burn_sizzle")
    y = d.sosfilt(d.sos_cat(d.butter_lp(6000.0, 4), d.bq_highshelf(3000.0, -3.0, 0.8)), x)
    # warm frying plasma texture (400-1500 Hz crackle) so the sizzle keeps body once the fizz is gone
    rng = np.random.default_rng(220700)
    n = len(y)
    t = np.arange(n) / SR
    env = np.abs(d.sosfilt(d.butter_lp(30.0, 2), np.abs(y)))
    env /= env.max() + 1e-12
    grains = (rng.random(n) < 0.03) * rng.standard_normal(n) + 0.25 * rng.standard_normal(n)
    fry = d.sosfilt(d.butter_bp(380.0, 1500.0, 2), grains) * env * (1.0 + 0.3 * np.sin(TAU * 37.0 * t))
    y = y + cf.level_to(fry, y, -2.0)
    return d.fade(y, 0.5, 15.0)


def _resample(x: np.ndarray, ratio: float) -> np.ndarray:
    """Pitch/time scale by `ratio` (<1 = lower & longer) with linear interpolation + anti-alias LP."""
    x = d.sosfilt(d.butter_lp(min(16000.0, 18000.0 * ratio), 4), x)
    n_out = int(len(x) / ratio)
    return np.interp(np.arange(n_out) * ratio, np.arange(len(x)), x)


def _match_warmth(y: np.ndarray, target_centroid: float = 1250.0) -> np.ndarray:
    """Deterministic high-shelf search so all four clash variants share the same timbral warmth."""
    best, best_err = y, 1e9
    for g in np.arange(0.0, -10.5, -0.5):
        z = d.sosfilt(d.bq_highshelf(2000.0, float(g), 0.8), y) if g < 0 else y
        f, P = d.spectrum(z, SR)
        c = d.centroid(f, P)
        err = abs(c - target_centroid)
        if err < best_err:
            best, best_err = z, err
        if c <= target_centroid:
            break
    return best


def saber_clash(variant: int) -> np.ndarray:
    x = _src(f"saber_clash_{variant}")
    if variant == 2:
        # re-seed: the v2.1 clash_2 master was a 0.98-correlated copy of clash_1 -> new pitch, new crackle
        rng = np.random.default_rng(220720)
        x = _resample(x, 0.90)
        n = len(x)
        t = np.arange(n) / SR
        env = np.abs(d.sosfilt(d.butter_lp(25.0, 2), np.abs(x)))
        env /= env.max() + 1e-12
        crack = (rng.random(n) < 0.02) * rng.standard_normal(n) * 3.0 + rng.standard_normal(n) * 0.3
        crack = d.sosfilt(d.butter_bp(500.0, 3500.0, 2), crack) * env * np.exp(-t / 0.5)
        x = x + cf.level_to(crack, x, -7.0)
        x = d.sosfilt(d.bq_peak(420.0, 2.5, 0.8), x)
    if variant in (3, 4):
        x = d.sosfilt(d.sos_cat(d.butter_lp(7000.0, 4), d.bq_peak(260.0, 3.0, 0.9)), x)
    return d.fade(_match_warmth(x), 0.3, 40.0)


# ==============================================================================
# S2 - LIGHTSABER HUMS (seamless: every partial / modulation on the 1/T grid)
# ==============================================================================


def _hum(T: float, f0: float, seed: int, tilt: float = 1.05, buzz: float = 0.35, grain: float = 0.12,
         lp: float = 1400.0, reson: tuple[float, float] = (330.0, 560.0), sr: int = SR) -> np.ndarray:
    rng = np.random.default_rng(seed)
    t = d.time_axis(T, sr)
    n = len(t)
    g = 1.0 / T
    assert abs(f0 * T - round(f0 * T)) < 1e-9, "f0 must sit on the loop grid"
    ph = TAU * f0 * t
    ph2 = TAU * (f0 + g) * t
    motor = np.zeros(n)
    motor2 = np.zeros(n)
    phis = rng.uniform(0, TAU, 14)
    for k in range(1, 15):
        a = k ** -tilt * (1.25 if k % 2 else 0.8)
        motor += a * np.sin(k * ph + phis[k - 1])
        motor2 += a * np.sin(k * ph2 + phis[k - 1] * 0.7)
    # vacuum-tube / picture-tube buzz: band-limited pulse train through two warm resonances
    pulse = np.zeros(n)
    for k in range(1, int(min(40, 0.45 * sr / f0))):
        pulse += np.sin(k * ph)
    pulse /= np.std(pulse) + 1e-12
    bz = d.sosfilt(d.sos_cat(d.bq_bandpass(reson[0], 2.5, sr)), pulse, sr, circular=True) + \
        0.7 * d.sosfilt(d.bq_bandpass(reson[1], 2.5, sr), pulse, sr, circular=True)
    flutter = 1.0 + 0.25 * cf.smooth_noise(n, 18.0, rng, sr, circular=True)
    bz *= flutter
    # pitch-synchronous grain + subtle warm plasma-ion air (gives real-hum texture, non-zero spectral flatness)
    gr = d.band_noise(n, 150.0, 750.0, rng, sr, order=2, color="pink", circular=True)
    mnorm = motor / (np.max(np.abs(motor)) + 1e-12)
    gr *= 0.55 + 0.45 * mnorm
    ion = d.band_noise(n, 220.0, 2600.0, rng, sr, order=2, color="pink", circular=True) * (0.7 + 0.3 * mnorm)
    wob = 1.0 + 0.05 * np.sin(TAU * 2 * g * t + 0.3)
    y = (motor + 0.5 * motor2) * wob
    y = (y + cf.level_to(bz, y, 20 * math.log10(buzz))
         + cf.level_to(gr, y, 20 * math.log10(grain))
         + cf.level_to(ion, y, -25.0))
    y = d.sosfilt(d.sos_cat(d.butter_hp(55.0, 2, sr), d.butter_lp(lp * 1.15, 2, sr)), y, sr, circular=True)
    return d.best_loop_rotation(y)


def saber_hum() -> np.ndarray:
    return _hum(4.0, 92.0, 220800, tilt=1.05, buzz=0.40, grain=0.14, lp=1400.0)


def saber_hum_deep() -> np.ndarray:
    return _hum(2.0, 75.0, 220810, tilt=1.2, buzz=0.32, grain=0.12, lp=1100.0, reson=(280.0, 470.0))


def saber_hum_bright() -> np.ndarray:
    return _hum(2.0, 110.0, 220820, tilt=0.9, buzz=0.5, grain=0.18, lp=1800.0, reson=(390.0, 640.0))


def saber_hum_unstable() -> np.ndarray:
    T = 2.0
    rng = np.random.default_rng(220830)
    base = _hum(T, 88.0, 220831, tilt=1.0, buzz=0.55, grain=0.22, lp=1600.0, reson=(310.0, 590.0))
    n = len(base)
    t = np.arange(n) / SR
    flick = 1.0 + 0.22 * cf.smooth_noise(n, 9.0, rng, circular=True)
    y = base * flick
    crackle = np.zeros(n)
    for _ in range(70):
        g = cf.resonate(cf.burst(rng.uniform(0.8, 3.5), rng, 0.8), [(rng.uniform(700, 2600), 2.0, 1.0)], tail_s=0.01)
        cf.place(crackle, g, rng.uniform(0, T), rng.uniform(0.2, 1.0), circular=True)
    crackle = d.sosfilt(d.sos_cat(d.butter_lp(4500.0, 4), d.bq_highshelf(3000.0, -4.0)), crackle, circular=True)
    y = y + cf.level_to(crackle, y, -9.0)
    return d.best_loop_rotation(y)


# ==============================================================================
# S5 - DOJO, AMBIENCE, VENATOR, SCORE
# ==============================================================================


def dojo_remote_charge() -> np.ndarray:
    rng = np.random.default_rng(220900)
    dur = 0.62
    t = d.time_axis(dur)
    n = len(t)
    u = t / dur
    f = 220.0 + 640.0 * u ** 1.3                      # peak sweep 860 Hz (<= 900)
    f *= 1.0 + 0.006 * np.sin(TAU * 7.0 * t)
    ph = d.phase_from_freq(f)
    whine = (np.sin(ph) + 0.2 * np.sin(2 * ph + 0.4)) * (0.2 + 0.8 * u ** 1.5) * np.minimum(1.0, (dur - t) / 0.04)
    hum = (np.sin(TAU * 180.0 * t) + 0.3 * np.sin(TAU * 360.0 * t + 0.6)) * 0.35
    cap = d.band_noise(n, 300.0, 1100.0, rng, color="pink") * u ** 2 * 0.25
    y = whine + hum + cap
    ticks = np.zeros(n)
    for t0 in (0.06, 0.19, 0.31, 0.44, 0.53):
        s = cf.steel_latch(rng, body_hz=rng.uniform(1500, 1800), metal=(rng.uniform(2400, 2900), rng.uniform(3500, 4300)), dur_ms=2.0, weight=0.7)
        cf.place(ticks, s, t0, rng.uniform(0.7, 1.0))
    ticks = d.sosfilt(d.butter_bp(1500.0, 4500.0, 2), ticks)
    y = y + cf.level_to(ticks, y, -16.0)
    y = d.sosfilt(d.sos_cat(d.butter_lp(4800.0, 4), d.butter_hp(90.0, 2)), y)
    return d.fade(y, 3.0, 25.0)


def dojo_wave_gong() -> np.ndarray:
    """6.0 s unclipped bronze gong: 98 Hz fundamental (-6 dB) + inharmonic partials, natural decay."""
    rng = np.random.default_rng(220910)
    dur = 6.0
    t = d.time_axis(dur)
    f1 = 98.0
    # (ratio, rel_db, decay_tau_s, beat_hz)
    partials = [(1.00, -6.0, 1.05, 0.35), (1.52, -1.5, 0.95, 0.5), (2.00, 0.0, 0.86, 0.7), (2.44, -2.0, 0.74, 0.4),
                (2.83, -3.5, 0.66, 0.9), (3.37, -5.0, 0.55, 0.6), (4.10, -7.5, 0.45, 1.1), (4.92, -10.0, 0.36, 0.8),
                (5.80, -13.0, 0.30, 1.3), (7.10, -17.0, 0.22, 1.0), (8.60, -21.0, 0.17, 1.6)]
    y = np.zeros(len(t))
    for r, db, tau, beat in partials:
        f = f1 * r * (1.0 + 0.004 * np.exp(-t / 0.4))     # tiny pitch settle after the strike
        ph = d.phase_from_freq(f, phase0=rng.uniform(0, TAU))
        a = 10 ** (db / 20)
        y += a * (np.sin(ph) * 0.7 + 0.3 * np.sin(ph + TAU * beat * t)) * np.exp(-t / tau)
    y *= cf.attack_env(t, 0.004)
    mallet = d.band_noise(len(t), 80.0, 900.0, rng, color="pink") * np.exp(-t / 0.02) * cf.attack_env(t, 0.001)
    y = y + cf.level_to(mallet, y, -20.0)
    bloom = d.band_noise(len(t), 250.0, 1400.0, rng, color="pink") * cf.attack_env(t, 0.25) * np.exp(-t / 0.9)
    y = y + cf.level_to(bloom, y, -24.0)
    y = d.sosfilt(d.sos_cat(d.butter_hp(45.0, 2), d.butter_lp(3500.0, 4)), y)
    return d.fade(y, 0.0, 300.0)   # fade only over the last 0.3 s (< -50 dB there already)


def dojo_remote_beacon() -> np.ndarray:
    """Seamless 2.0 s: 180 Hz repulsor hum + directional 1.5-6 kHz servo air at -22 dB."""
    T = 2.0
    rng = np.random.default_rng(220920)
    t = d.time_axis(T)
    n = len(t)
    hum = np.sin(TAU * 180.0 * t) + 0.35 * np.sin(TAU * 360.0 * t + 0.4) + 0.15 * np.sin(TAU * 540.0 * t + 1.2) \
        + 0.25 * np.sin(TAU * 90.0 * t + 0.2)
    hum *= 1.0 + 0.06 * np.sin(TAU * 3.0 * t) + 0.03 * np.sin(TAU * 7.5 * t + 1.0)
    air = d.band_noise(n, 1500.0, 6000.0, rng, order=2, color="pink", circular=True)
    air *= 1.0 + 0.3 * np.sin(TAU * 1.5 * t + 0.5)
    y = hum + cf.level_to(air, hum, -22.0)
    y = d.sosfilt(d.sos_cat(d.butter_hp(70.0, 2), d.butter_lp(6500.0, 4)), y, circular=True)
    return d.best_loop_rotation(y)


def _stereo_bed(n: int, lo: float, hi: float, rng: np.random.Generator, corr: float = 0.35, color: str = "pink",
                sr: int = SR48, order: int = 2) -> np.ndarray:
    c = d.band_noise(n, lo, hi, rng, sr, order=order, color=color, circular=True)
    l = d.band_noise(n, lo, hi, rng, sr, order=order, color=color, circular=True)
    r = d.band_noise(n, lo, hi, rng, sr, order=order, color=color, circular=True)
    a = math.sqrt(corr)
    b = math.sqrt(1 - corr)
    return np.stack([a * c + b * l, a * c + b * r], axis=1)


def _periodic_mod(n: int, T: float, rng: np.random.Generator, k_max: int = 6, depth: float = 0.5, sr: int = SR48) -> np.ndarray:
    t = np.arange(n) / sr
    m = np.zeros(n)
    for k in range(1, k_max + 1):
        m += rng.normal(0, 1.0 / k) * np.sin(TAU * k / T * t + rng.uniform(0, TAU))
    m /= np.max(np.abs(m)) + 1e-12
    return 1.0 + depth * m


def _pan_place(buf: np.ndarray, sig: np.ndarray, t0: float, pan: float, gain: float, sr: int = SR48) -> None:
    """Circular stereo placement with equal-power level + up to 0.45 ms ITD."""
    th = (pan + 1) * math.pi / 4
    gl, gr = math.cos(th) * gain, math.sin(th) * gain
    itd = int(abs(pan) * 0.00045 * sr)
    dl = itd if pan > 0 else 0
    dr = itd if pan < 0 else 0
    n = len(buf)
    i0 = int(t0 * sr)
    idx_l = (i0 + dl + np.arange(len(sig))) % n
    idx_r = (i0 + dr + np.arange(len(sig))) % n
    np.add.at(buf[:, 0], idx_l, sig * gl)
    np.add.at(buf[:, 1], idx_r, sig * gr)


def _finish_bed(y: np.ndarray, hp: float, lp: float, sr: int = SR48) -> np.ndarray:
    y = d.sosfilt(d.sos_cat(d.butter_hp(hp, 2, sr), d.butter_lp(lp, 4, sr)), y, sr, circular=True)
    return d.best_loop_rotation(y)


def night_wind() -> np.ndarray:
    """48 kHz stereo seamless 10 s wind with real air texture above 160 Hz (gusts = moving spectral focus)."""
    T = 10.0
    rng = np.random.default_rng(221000)
    n = int(T * SR48)
    bands = [(160.0, 300.0, 0.0), (300.0, 550.0, -2.0), (550.0, 900.0, -5.0), (900.0, 1500.0, -9.0), (1500.0, 2600.0, -15.0)]
    y = np.zeros((n, 2))
    for lo, hi, db in bands:
        b = _stereo_bed(n, lo, hi, rng, corr=0.3, color="pink")
        m = _periodic_mod(n, T, rng, 5, 0.65)
        y += b * (m ** 2)[:, None] * 10 ** (db / 20)
    rumble = _stereo_bed(n, 45.0, 160.0, rng, corr=0.6, color="brown") * _periodic_mod(n, T, rng, 3, 0.4)[:, None]
    y += rumble * 0.35
    return _finish_bed(y, 40.0, 4000.0)


def _boom(rng: np.random.Generator, sr: int = SR48) -> np.ndarray:
    dur = rng.uniform(1.2, 2.0)
    t = np.arange(int(dur * sr)) / sr
    f = 55.0 + 40.0 * np.exp(-t / 0.08)
    y = np.sin(d.phase_from_freq(f, sr)) * np.exp(-t / 0.35) * cf.attack_env(t, 0.01)
    y += d.band_noise(len(t), 60.0, 500.0, rng, sr, color="brown") * np.exp(-t / 0.45) * cf.attack_env(t, 0.03) * 0.6
    return d.sosfilt(d.butter_lp(rng.uniform(380.0, 700.0), 4, sr), y, sr)


def _distant_pop(rng: np.random.Generator, sr: int = SR48) -> np.ndarray:
    dur = 0.18
    t = np.arange(int(dur * sr)) / sr
    f = 380.0 + 1400.0 * np.exp(-t / 0.018)
    y = np.sin(d.phase_from_freq(f, sr)) * np.exp(-t / 0.05) * cf.attack_env(t, 0.002)
    return d.sosfilt(d.butter_lp(1800.0, 4, sr), y, sr)


def ambient_distant_battle_stereo() -> np.ndarray:
    T = 12.0
    rng = np.random.default_rng(221010)
    n = int(T * SR48)
    y = _stereo_bed(n, 30.0, 220.0, rng, corr=0.55, color="brown") * _periodic_mod(n, T, rng, 4, 0.35)[:, None]
    y += _stereo_bed(n, 200.0, 900.0, rng, corr=0.2) * 0.18 * _periodic_mod(n, T, rng, 6, 0.5)[:, None]
    ev = np.zeros((n, 2))
    for _ in range(7):
        _pan_place(ev, _boom(rng), rng.uniform(0, T), rng.uniform(-0.9, 0.9), rng.uniform(0.5, 1.0))
    for _ in range(38):
        burst_t = rng.uniform(0, T)
        pan = rng.uniform(-1, 1)
        for k in range(int(rng.integers(1, 4))):
            _pan_place(ev, _distant_pop(rng), burst_t + k * rng.uniform(0.09, 0.16), pan, rng.uniform(0.06, 0.18))
    y = y + ev * (np.sqrt(np.mean(y ** 2)) / (np.sqrt(np.mean(ev ** 2)) + 1e-12)) * 1.1
    return _finish_bed(y, 28.0, 2400.0)


def ambient_temple_roomtone_stereo() -> np.ndarray:
    T = 12.0
    rng = np.random.default_rng(221020)
    n = int(T * SR48)
    air = _stereo_bed(n, 80.0, 1800.0, rng, corr=0.25)
    room = d.sosfilt(d.sos_cat(d.bq_peak(110.0, 4.0, 3.0, SR48), d.bq_peak(165.0, 3.0, 3.0, SR48), d.bq_peak(232.0, 2.0, 3.0, SR48)),
                     air, SR48, circular=True)
    y = room * _periodic_mod(n, T, rng, 3, 0.12)[:, None]
    # fountain: continuous soft water wash + small droplet grains (warm, below ~2.2 kHz)
    wash = _stereo_bed(n, 300.0, 2200.0, rng, corr=0.4) * 0.5
    drops = np.zeros((n, 2))
    for _ in range(int(T * 55)):
        m = int(rng.uniform(0.006, 0.02) * SR48)
        tt = np.arange(m) / SR48
        f0 = rng.uniform(420.0, 1500.0)
        bub = np.sin(TAU * np.cumsum(f0 * (1 + 0.6 * tt / tt[-1])) / SR48) * np.exp(-tt / (m / SR48 / 3)) * cf.attack_env(tt, 0.0005)
        _pan_place(drops, bub, rng.uniform(0, T), rng.uniform(-0.5, 0.2), rng.uniform(0.02, 0.09))
    fountain = d.sosfilt(d.butter_lp(2400.0, 2, SR48), wash + drops, SR48, circular=True)
    y = y + fountain * (np.sqrt(np.mean(y ** 2)) / (np.sqrt(np.mean(fountain ** 2)) + 1e-12)) * 0.6
    return _finish_bed(y, 50.0, 3600.0)


def ambient_venator_bridge_stereo() -> np.ndarray:
    T = 12.0
    rng = np.random.default_rng(221030)
    n = int(T * SR48)
    t = np.arange(n) / SR48
    vent = _stereo_bed(n, 110.0, 1200.0, rng, corr=0.3)
    vent = d.sosfilt(d.bq_peak(420.0, 2.0, 1.2, SR48), vent, SR48, circular=True)
    drone = (np.sin(TAU * 42.0 * t) + 0.5 * np.sin(TAU * 84.0 * t + 0.3) + 0.35 * np.sin(TAU * 126.0 * t + 1.0)
             + 0.2 * np.sin(TAU * 168.0 * t + 2.0)) * (1.0 + 0.08 * np.sin(TAU * 0.5 * t))
    y = vent * 0.6 + np.stack([drone, drone * 0.96], axis=1) * 0.25
    relays = np.zeros((n, 2))
    for _ in range(14):
        s = cf.steel_latch(rng, body_hz=rng.uniform(700, 1000), metal=(rng.uniform(1600, 2100),), dur_ms=2.0, weight=0.5)
        s = np.interp(np.arange(int(len(s) * SR48 / SR)) * SR / SR48, np.arange(len(s)), s)
        _pan_place(relays, s, rng.uniform(0, T), rng.uniform(-0.8, 0.8), rng.uniform(0.01, 0.03))
    y = y + relays * (np.sqrt(np.mean(y ** 2)) / (np.sqrt(np.mean(relays ** 2)) + 1e-12)) * 0.15
    return _finish_bed(y, 30.0, 3200.0)


def venator_reactor_hum() -> np.ndarray:
    """Seamless 4.0 s Venator reactor turbine hum, 42-180 Hz."""
    T = 4.0
    rng = np.random.default_rng(221040)
    t = d.time_axis(T)
    n = len(t)
    throb = 1.0 + 0.10 * np.sin(TAU * 0.5 * t) + 0.05 * np.sin(TAU * 1.75 * t + 0.6)
    y = (np.sin(TAU * 42.0 * t) + 0.55 * np.sin(TAU * 84.0 * t + 0.4) + 0.3 * np.sin(TAU * 63.0 * t + 1.2)
         + 0.35 * np.sin(TAU * 126.0 * t + 0.9) + 0.2 * np.sin(TAU * 168.0 * t + 2.1) + 0.12 * np.sin(TAU * 42.25 * t)) * throb
    rush = d.band_noise(n, 60.0, 180.0, rng, color="brown", circular=True) * (1.0 + 0.2 * np.sin(TAU * 1.0 * t))
    y = y + cf.level_to(rush, y, -12.0)
    y = d.sosfilt(d.sos_cat(d.butter_hp(30.0, 4), d.butter_lp(190.0, 4)), y, circular=True)
    return d.best_loop_rotation(y)


def venator_hull_groan() -> np.ndarray:
    """Cinematic starship bulkhead creak/groan (45-260 Hz stick-slip resonances)."""
    rng = np.random.default_rng(221050)
    dur = 2.6
    t = d.time_axis(dur)
    n = len(t)
    rate = 14.0 + 18.0 * np.sin(math.pi * np.clip(t / dur, 0, 1)) ** 1.5
    rate *= 1.0 + 0.15 * cf.smooth_noise(n, 3.0, rng)
    ph = np.cumsum(rate) / SR
    ticks = np.diff(np.floor(ph), prepend=0.0) * rng.uniform(0.5, 1.0, n)
    exc = d.sosfilt(d.butter_lp(600.0, 2), ticks + 0.02 * rng.standard_normal(n))
    modes_a = [(48.0, 9.0, 1.0), (71.0, 10.0, 0.8), (103.0, 12.0, 0.7), (147.0, 12.0, 0.55), (198.0, 10.0, 0.4), (251.0, 9.0, 0.3)]
    modes_b = [(f * 1.045, q, g) for f, q, g in modes_a]
    ya = cf.resonate(exc, modes_a, tail_s=0.0)[:n]
    yb = cf.resonate(exc, modes_b, tail_s=0.0)[:n]
    x = np.clip(t / dur, 0, 1)
    y = ya * (1 - x) + yb * x
    stress = d.band_noise(n, 45.0, 260.0, rng, color="brown") * np.sin(math.pi * x) ** 2
    y = y + cf.level_to(stress, y, -10.0)
    y *= np.sin(math.pi * x) ** 0.6
    y = d.sosfilt(d.sos_cat(d.butter_hp(35.0, 4), d.butter_lp(280.0, 4)), y)
    return d.fade(y, 60.0, 250.0)


_SCORE_CACHE: dict[str, np.ndarray] = {}


def _score_stereo(name: str) -> np.ndarray:
    """Re-renders generate_aaa_audio_pack.py's phase-aligned adaptive stems at 44.1 kHz, then widens them
    with a circular (loop-safe) decorrelated side channel (bass kept mono below ~250 Hz)."""
    if not _SCORE_CACHE:
        aaa = importlib.import_module("generate_aaa_audio_pack")
        with tempfile.TemporaryDirectory(prefix="o66_score_") as tmp:
            aaa.OUT_DIR = Path(tmp)
            aaa.SR_MUSIC = SR
            aaa.synth_adaptive_music_layers()
            for p in Path(tmp).glob("score_layer_*.wav"):
                x, sr = d.read_wav(p)
                assert sr == SR
                _SCORE_CACHE[p.stem] = d.to_mono(x)
    x = _SCORE_CACHE[name]
    rng = np.random.default_rng(221100 + sum(map(ord, name)))
    m = int(0.018 * SR)
    fir = rng.standard_normal(m) * np.exp(-np.arange(m) / (0.006 * SR))
    fir /= np.sqrt(np.sum(fir ** 2))
    hw = np.zeros(len(x))
    hw[:m] = fir
    side = np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(hw), len(x))
    side = d.sosfilt(d.butter_hp(250.0, 2), side, circular=True)
    w = 0.32
    y = np.stack([x + w * side, x - w * side], axis=1)
    return d.best_loop_rotation(y)


# ==============================================================================
# REGISTRY (filename stem -> (builder, sample rate))
# ==============================================================================

Builder = Callable[[], np.ndarray]
REGISTRY: dict[str, tuple[Builder, int]] = {}


def _reg(name: str, fn: Builder, sr: int = SR) -> None:
    REGISTRY[name] = (fn, sr)


# S1 bright outliers
_reg("saber_burn_sizzle", saber_burn_sizzle)
_reg("saber_scrape_loop", saber_scrape_loop_eq)
for _n in ("saber_ignite", "saber_ignite_2"):
    _reg(_n, lambda _n=_n: saber_ignite_eq(_n))
for _n in ("saber_retract", "saber_retract_2"):
    _reg(_n, lambda _n=_n: saber_retract_eq(_n))
for _n in ("blaster_deflect", "blaster_deflect_perfect"):
    _reg(_n, lambda _n=_n: blaster_deflect_eq(_n))
for _c in ("blue", "cyan", "green", "indigo", "magenta", "orange", "purple", "red", "white", "yellow"):
    _reg(f"kyber_select_{_c}", lambda _c=_c: kyber_eq(f"kyber_select_{_c}"))
for _v in (1, 2, 3, 4):
    _reg(f"saber_clash_{_v}", lambda _v=_v: saber_clash(_v))
# S2 hums
_reg("saber_hum", saber_hum)
_reg("saber_hum_deep", saber_hum_deep)
_reg("saber_hum_bright", saber_hum_bright)
_reg("saber_hum_unstable", saber_hum_unstable)
# S3 force
_reg("force_push_charge", cf.force_push_charge)
_reg("force_push_charge_loop", cf.force_push_charge_loop)
_reg("force_push_release", lambda: cf.force_push_release(1))
_reg("force_push_release_2", lambda: cf.force_push_release(2))
_reg("force_pull", cf.force_pull)
_reg("force_grab_loop", cf.force_grab_loop)
_reg("force_crush_build_loop", cf.force_crush_build_loop)
_reg("force_slam_boom", cf.force_slam_boom)
_reg("force_tk_lock", cf.force_tk_lock)
_reg("force_whip_throw", cf.force_whip_throw)
_reg("force_precision_evade", cf.force_precision_evade)
_reg("force_wall_splat", cf.force_wall_splat)
# S3 blasters
_reg("blaster_dc15s", lambda: cf.blaster_dc15s(1))
_reg("blaster_dc15s_2", lambda: cf.blaster_dc15s(2))
_reg("blaster_dc15s_3", lambda: cf.blaster_dc15s(3))
_reg("blaster_dc17", lambda: cf.blaster_dc17(1))
_reg("blaster_dc17_2", lambda: cf.blaster_dc17(2))
_reg("blaster_distant_pop", cf.blaster_distant_pop)
_reg("blaster_tail_temple", cf.blaster_tail_temple)
_reg("blaster_tail_venator", cf.blaster_tail_venator)
_reg("blaster_tail_exterior", cf.blaster_tail_exterior)
# S3 cooling
_reg("blaster_overheat", cf.blaster_overheat)
_reg("blaster_cool_success", cf.blaster_cool_success)
_reg("blaster_super_cool", cf.blaster_super_cool)
_reg("blaster_cool_fail", cf.blaster_cool_fail)
_reg("blaster_thermal_tick", cf.blaster_thermal_tick)
# S3 footsteps / foley
_reg("footstep_trooper", lambda: cf.footstep_trooper(221201))
_reg("footstep_trooper_2", lambda: cf.footstep_trooper(221202))
_reg("footstep_trooper_3", lambda: cf.footstep_trooper(221203))
for _i in (1, 2, 3, 4):
    _reg(f"footstep_trooper_heel_{_i}", lambda _i=_i: cf.footstep_trooper(221210 + _i, "heel"))
    _reg(f"footstep_trooper_toe_{_i}", lambda _i=_i: cf.footstep_trooper(221220 + _i, "toe"))
_reg("footstep_jedi", lambda: cf.footstep_jedi(221231))
_reg("footstep_jedi_2", lambda: cf.footstep_jedi(221232))
_reg("footstep_jedi_3", lambda: cf.footstep_jedi(221233))
_reg("footstep_metal_1", lambda: cf.footstep_metal(221241))
_reg("footstep_metal_2", lambda: cf.footstep_metal(221242))
_reg("footstep_carpet_1", lambda: cf.footstep_carpet(221251))
_reg("footstep_carpet_2", lambda: cf.footstep_carpet(221252))
_reg("trooper_armor_rattle_1", lambda: cf.trooper_armor_rattle(221261))
_reg("trooper_armor_rattle_2", lambda: cf.trooper_armor_rattle(221262))
_reg("robe_fabric_whoosh_1", lambda: cf.robe_fabric_whoosh(221271))
_reg("robe_fabric_whoosh_2", lambda: cf.robe_fabric_whoosh(221272))
_reg("armor_impact_1", lambda: cf.armor_impact(221281))
_reg("armor_impact_2", lambda: cf.armor_impact(221282))
_reg("armor_impact_3", lambda: cf.armor_impact(221283))
_reg("prop_shatter_1", lambda: cf.prop_shatter(221291))
_reg("prop_shatter_2", lambda: cf.prop_shatter(221292))
# S3 voices
for _n in cf.COMM_LINES:
    _reg(_n, lambda _n=_n: cf.clone_comm(_n))
for _v in (1, 2, 3):
    _reg(f"clone_pain_{_v}", lambda _v=_v: cf.clone_pain(_v))
for _v in (1, 2):
    _reg(f"clone_death_{_v}", lambda _v=_v: cf.clone_death(_v))
# S5 dojo / ambience / venator / score
_reg("dojo_remote_charge", dojo_remote_charge)
_reg("dojo_wave_gong", dojo_wave_gong)
_reg("dojo_remote_beacon", dojo_remote_beacon)
_reg("night_wind", night_wind, SR48)
_reg("ambient_distant_battle_stereo", ambient_distant_battle_stereo, SR48)
_reg("ambient_temple_roomtone_stereo", ambient_temple_roomtone_stereo, SR48)
_reg("ambient_venator_bridge_stereo", ambient_venator_bridge_stereo, SR48)
_reg("venator_reactor_hum", venator_reactor_hum)
_reg("venator_hull_groan", venator_hull_groan)
for _n in ("score_layer_stealth", "score_layer_combat", "score_layer_climax"):
    _reg(_n, lambda _n=_n: _score_stereo(_n))


def build(name: str) -> Path:
    fn, sr = REGISTRY[name]
    y = np.asarray(fn(), dtype=np.float64)
    y = y - (y.mean(axis=0) if y.ndim == 2 else y.mean())
    return d.write_wav(OUT_DIR / f"{name}.wav", y, sr, peak_db=-1.5)


def main() -> int:
    ap = argparse.ArgumentParser(description="Order 66 v2.2.0 DSP audio overhaul generator")
    ap.add_argument("--only", nargs="*", help="subset of WAV stems")
    ap.add_argument("--list", action="store_true", help="list owned WAV stems and exit")
    args = ap.parse_args()
    if args.list:
        print("\n".join(sorted(REGISTRY)))
        return 0
    names = list(REGISTRY)
    if args.only:
        unknown = [s for s in args.only if Path(s).stem not in REGISTRY]
        if unknown:
            print(f"ERROR: not owned by this generator: {unknown}")
            return 1
        names = [Path(s).stem for s in args.only]
    print(f"=== ORDER 66 v2.2.0 AUDIO OVERHAUL: {len(names)} WAVs -> {OUT_DIR} ===")
    for nm in names:
        p = build(nm)
        print(f"  wrote {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
