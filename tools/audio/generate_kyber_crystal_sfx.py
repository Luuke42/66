"""Synthesize canon-inspired per-crystal Kyber selection chimes, harmonic lightsaber hum layers,
and molten plasma burn-sizzle SFX (44.1 kHz 16-bit mono WAVs).

Outputs in assets/audio/:
  - kyber_select_<id>.wav   (all 10 crystals: unique musical Ilum crystal resonance + crystal-tuned ignite snap)
  - saber_hum_bright.wav    (airy crystalline upper-harmonic hum overtone for Cyan/White/Magenta/Yellow)
  - saber_hum_deep.wav      (menacing baritone sub-harmonic plasma thrum for Red/Purple/Orange/Indigo)
  - saber_hum_unstable.wav  (Kylo Ren cracked-kyber jagged plasma crackle loop)
  - saber_burn_sizzle.wav   (crisp molten stone/plastoid contact sizzle for scorch marks)

Run with Blender 5.3 bundled Python (numpy built-in):
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/generate_kyber_crystal_sfx.py
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIO_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT
SR = 44100


def read_wav_mono(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        ch = wf.getnchannels()
        nf = wf.getnframes()
        raw = np.frombuffer(wf.readframes(nf), dtype="<i2").astype(np.float32) / 32768.0
        if ch > 1:
            raw = raw.reshape(-1, ch).mean(axis=1)
        return raw


def write_wav_mono16(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    clipped = np.clip(samples, -0.99, 0.99)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def resample_pitch(samples: np.ndarray, ratio: float) -> np.ndarray:
    if abs(ratio - 1.0) < 1e-4:
        return samples.copy()
    n_new = max(1, int(round(samples.size / ratio)))
    x_old = np.linspace(0.0, 1.0, samples.size, dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, n_new, dtype=np.float32)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def normalize_peak(samples: np.ndarray, peak_db: float = -2.0) -> np.ndarray:
    peak = float(np.max(np.abs(samples)))
    if peak < 1e-6:
        return samples
    return samples * float(10.0 ** (peak_db / 20.0)) / peak


def one_pole_lowpass(x: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    rc = 1.0 / (math.tau * max(20.0, cutoff_hz))
    dt = 1.0 / float(sr)
    a = dt / (rc + dt)
    out = np.empty_like(x)
    y = 0.0
    for i in range(x.size):
        y += a * (float(x[i]) - y)
        out[i] = y
    return out


def fft_band_eq(samples: np.ndarray, low_gain: float, mid_gain: float, high_gain: float, sr: int = SR) -> np.ndarray:
    """Smooth 3-band spectral tilt via FFT (fast & zero-phase)."""
    n = samples.size
    spec = np.fft.rfft(samples)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    w_low = np.clip(1.0 - (freqs - 180.0) / 360.0, 0.0, 1.0)
    w_high = np.clip((freqs - 1200.0) / 2400.0, 0.0, 1.0)
    w_mid = np.clip(1.0 - w_low - w_high, 0.0, 1.0)
    gain = w_low * low_gain + w_mid * mid_gain + w_high * high_gain
    return np.fft.irfft(spec * gain, n=n).astype(np.float32)


def make_seamless_loop(samples: np.ndarray, xf_ms: float = 120.0, sr: int = SR) -> np.ndarray:
    xf = int(sr * xf_ms / 1000.0)
    body = samples[:-xf].copy()
    tail = samples[-xf:]
    theta = np.linspace(0.0, math.pi * 0.5, xf, dtype=np.float32)
    body[:xf] = body[:xf] * np.sin(theta) + tail * np.cos(theta)
    return body


def synth_kyber_select(
    ignite_base: np.ndarray,
    freqs_hz: list[float],
    ignite_pitch: float,
    eq_gains: tuple[float, float, float],
    crackle_amt: float,
    chime_decay: float,
    seed: int,
) -> np.ndarray:
    """Create a 0.92s Fallen-Order-style Ilum crystal resonance chime transitioning into the crystal's snap-hiss."""
    rng = np.random.default_rng(seed)
    dur = 0.92
    n = int(SR * dur)
    t = np.arange(n, dtype=np.float32) / float(SR)

    # 1. Resonant crystalline chime (pure bell/quartz partials with delicate shimmer beating)
    chime = np.zeros(n, dtype=np.float32)
    for idx, f0 in enumerate(freqs_hz):
        amp = 0.42 / (1.0 + idx * 0.48)
        detune = 1.0 + (0.0022 if idx % 2 == 0 else -0.0018)
        env = np.exp(-t * (chime_decay + idx * 0.85)) * np.clip(t / 0.012, 0.0, 1.0)
        chime += env * amp * (
            np.sin(math.tau * f0 * t)
            + 0.45 * np.sin(math.tau * f0 * detune * t + 0.7)
            + 0.18 * np.sin(math.tau * f0 * 2.004 * t + 1.3)
        )
    # Add glassy crystalline shimmer tail
    shimmer = np.sin(math.tau * (freqs_hz[-1] * 2.5) * t) * (0.5 + 0.5 * np.sin(math.tau * 7.5 * t))
    chime += shimmer * np.exp(-t * (chime_decay * 1.45)) * np.clip(t / 0.02, 0.0, 1.0) * 0.09

    # 2. Crystal-tuned lightsaber snap-hiss ignite starting 0.065s after crystal chime touch
    ign = resample_pitch(ignite_base, ignite_pitch)
    ign = fft_band_eq(ign, eq_gains[0], eq_gains[1], eq_gains[2])
    ign = normalize_peak(ign, peak_db=-3.0)
    offset = int(0.065 * SR)
    ign_layer = np.zeros(n, dtype=np.float32)
    copy_len = min(ign.size, n - offset)
    if copy_len > 0:
        ign_layer[offset:offset + copy_len] = ign[:copy_len]
        # Smooth tail fade so clip ends cleanly with zero click
        fade_n = min(int(0.14 * SR), copy_len // 2)
        ign_layer[offset + copy_len - fade_n:offset + copy_len] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    # 3. Optional bled/unstable plasma crackle layer (for Red / Orange / Purple menace)
    crackle_layer = np.zeros(n, dtype=np.float32)
    if crackle_amt > 0.01:
        white = rng.normal(0.0, 1.0, n).astype(np.float32)
        # Random plasma snap impulses
        pulses = (rng.random(n) > 0.9965).astype(np.float32) * rng.uniform(0.6, 1.4, n).astype(np.float32)
        burst = np.convolve(pulses, np.exp(-np.arange(140, dtype=np.float32) / 24.0), mode="same")
        crackle_raw = fft_band_eq(white * 0.25 + burst * 1.1, 0.35, 1.1, 1.7)
        c_env = np.clip((t - 0.05) / 0.04, 0.0, 1.0) * np.exp(-np.maximum(0.0, t - 0.14) * 3.2)
        crackle_layer = crackle_raw * c_env * crackle_amt

    mixed = chime * 0.54 + ign_layer * 0.72 + crackle_layer * 0.36
    # End micro-fade
    fo = int(0.03 * SR)
    mixed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    mixed -= float(np.mean(mixed))
    return normalize_peak(mixed, peak_db=-1.8)


def build_hum_layers(hum_base: np.ndarray) -> None:
    """Synthesize 3 seamless 2.0s harmonic overtone hum loops blended per crystal/style at runtime."""
    n = int(SR * 2.12)
    t = np.arange(n, dtype=np.float32) / float(SR)

    # 1. Bright airy crystalline hum overtone (Cyan, White, Yellow, Magenta)
    bright = (
        0.42 * np.sin(math.tau * 220.0 * t + 0.3 * np.sin(math.tau * 2.5 * t))
        + 0.28 * np.sin(math.tau * 330.0 * t + 0.2 * np.sin(math.tau * 3.5 * t))
        + 0.18 * np.sin(math.tau * 441.5 * t)
        + 0.10 * np.sin(math.tau * 660.0 * t) * (0.65 + 0.35 * np.sin(math.tau * 4.0 * t))
    )
    # Blend gentle high-passed real saber_hum texture
    tiled = np.resize(hum_base, n)
    bright = bright * 0.55 + fft_band_eq(tiled, 0.08, 0.55, 1.85) * 0.45
    bright = make_seamless_loop(bright, xf_ms=120.0)
    bright -= float(np.mean(bright))
    bright = normalize_peak(bright, peak_db=-5.0)
    write_wav_mono16(AUDIO_DIR / "saber_hum_bright.wav", bright)
    print(f"WROTE saber_hum_bright.wav ({bright.size / SR:.2f}s)")

    # 2. Deep baritone sub-harmonic plasma thrum (Red, Purple, Orange, Indigo)
    deep = (
        0.55 * np.sin(math.tau * 62.0 * t + 0.45 * np.sin(math.tau * 3.0 * t))
        + 0.36 * np.sin(math.tau * 93.0 * t + 0.25 * np.sin(math.tau * 4.5 * t))
        + 0.22 * np.sin(math.tau * 124.0 * t) * (0.7 + 0.3 * np.sin(math.tau * 5.0 * t))
        + 0.10 * np.sin(math.tau * 186.0 * t)
    )
    deep = deep * 0.58 + fft_band_eq(tiled, 1.95, 0.65, 0.18) * 0.42
    deep = make_seamless_loop(deep, xf_ms=120.0)
    deep -= float(np.mean(deep))
    deep = normalize_peak(deep, peak_db=-4.5)
    write_wav_mono16(AUDIO_DIR / "saber_hum_deep.wav", deep)
    print(f"WROTE saber_hum_deep.wav ({deep.size / SR:.2f}s)")

    # 3. Kylo Ren cracked-kyber unstable crackling loop
    rng = np.random.default_rng(7701)
    growl = (
        0.48 * np.tanh(2.4 * np.sin(math.tau * 56.0 * t + 0.9 * np.sin(math.tau * 6.0 * t)))
        + 0.30 * np.sin(math.tau * 84.0 * t + 0.5 * np.sin(math.tau * 9.0 * t))
    )
    spikes = (rng.random(n) > 0.992).astype(np.float32) * rng.uniform(-1.0, 1.0, n).astype(np.float32)
    kernel = np.exp(-np.arange(180, dtype=np.float32) / 28.0) * np.cos(np.arange(180, dtype=np.float32) * 0.32)
    crackle = np.convolve(spikes, kernel, mode="same").astype(np.float32)
    fizz = fft_band_eq(rng.normal(0.0, 1.0, n).astype(np.float32), 0.15, 0.9, 1.9) * (0.45 + 0.55 * np.sin(math.tau * 13.0 * t) ** 2)
    unstable = growl * 0.48 + crackle * 0.85 + fizz * 0.22
    unstable = make_seamless_loop(unstable, xf_ms=120.0)
    unstable -= float(np.mean(unstable))
    unstable = normalize_peak(unstable, peak_db=-3.5)
    write_wav_mono16(AUDIO_DIR / "saber_hum_unstable.wav", unstable)
    print(f"WROTE saber_hum_unstable.wav ({unstable.size / SR:.2f}s)")


def build_burn_sizzle() -> None:
    """Crisp 0.42s molten stone/plastoid contact sizzle for lightsaber burn marks."""
    rng = np.random.default_rng(6609)
    n = int(SR * 0.42)
    t = np.arange(n, dtype=np.float32) / float(SR)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # High-frequency plasma searing hiss + micro-crackling sparks + subtle low heat thump
    hiss = fft_band_eq(noise, 0.12, 0.95, 2.2)
    sparks = (rng.random(n) > 0.994).astype(np.float32) * rng.uniform(0.5, 1.2, n).astype(np.float32)
    spark_sig = np.convolve(sparks, np.exp(-np.arange(95, dtype=np.float32) / 16.0), mode="same").astype(np.float32)
    thump = np.sin(math.tau * (145.0 * np.exp(-t * 9.0) + 55.0) * t) * np.exp(-t * 14.0)
    env = np.clip(t / 0.008, 0.0, 1.0) * np.exp(-t * 6.8)
    sig = (hiss * 0.46 + spark_sig * 0.65) * env + thump * 0.35
    fo = int(0.025 * SR)
    sig[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    sig -= float(np.mean(sig))
    sig = normalize_peak(sig, peak_db=-2.2)
    write_wav_mono16(AUDIO_DIR / "saber_burn_sizzle.wav", sig)
    print(f"WROTE saber_burn_sizzle.wav ({sig.size / SR:.2f}s)")


def main() -> int:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    ignite_base = read_wav_mono(AUDIO_DIR / "saber_ignite.wav")
    hum_base = read_wav_mono(AUDIO_DIR / "saber_hum.wav")

    # 10 Canon-inspired Kyber Crystal acoustic signatures:
    # (id, chime_freqs_hz, ignite_pitch, (low, mid, high) EQ, crackle_amt, chime_decay, seed)
    crystals = [
        ("blue",    [293.66, 440.00, 587.33], 1.00, (1.00, 1.05, 1.05), 0.00, 2.6, 101),  # Classic Guardian D5 pure 5th
        ("cyan",    [392.00, 587.33, 880.00], 1.12, (0.80, 1.05, 1.45), 0.00, 2.2, 102),  # Airy high crystalline shimmer
        ("green",   [329.63, 493.88, 739.99], 1.10, (0.95, 1.12, 1.35), 0.02, 2.8, 103),  # Luke ROTJ crisp bright snap-hiss
        ("yellow",  [261.63, 392.00, 659.25], 1.03, (1.05, 1.22, 1.02), 0.00, 2.3, 104),  # Temple Guard warm golden singing bowl
        ("orange",  [196.00, 293.66, 440.00], 0.87, (1.42, 1.10, 0.85), 0.14, 2.7, 105),  # Heavy industrial bass quartz thrum
        ("purple",  [220.00, 311.13, 440.00], 0.89, (1.38, 1.08, 0.92), 0.12, 2.5, 106),  # Mace Windu deep Vaapad baritone
        ("indigo",  [246.94, 369.99, 554.37], 0.93, (1.18, 1.05, 1.15), 0.04, 2.0, 107),  # Deep ethereal Force choir resonance
        ("magenta", [349.23, 523.25, 783.99], 1.08, (0.90, 1.18, 1.32), 0.06, 2.9, 108),  # Tight energetic high-voltage buzz
        ("white",   [440.00, 659.25, 987.77], 1.18, (0.68, 0.98, 1.62), 0.00, 1.9, 109),  # Ahsoka purified airy crystal ring
        ("red",     [146.83, 207.65, 293.66], 0.79, (1.65, 1.05, 1.18), 0.34, 2.4, 110),  # Bled Sith crystal dark sub-growl + crackle
    ]

    for cid, freqs, pitch, eq_g, crackle, decay, seed in crystals:
        wav = synth_kyber_select(ignite_base, freqs, pitch, eq_g, crackle, decay, seed)
        out = AUDIO_DIR / f"kyber_select_{cid}.wav"
        write_wav_mono16(out, wav)
        print(f"WROTE {out.name} ({wav.size / SR:.2f}s, {out.stat().st_size / 1024:.1f} KB)")

    build_hum_layers(hum_base)
    build_burn_sizzle()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
