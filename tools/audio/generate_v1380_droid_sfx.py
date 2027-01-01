"""Generate film-authentic procedural Star Wars droid SFX WAVs for Order 66 v1.38.0:
  - droid_gonk.wav        : Deep resonant hollow-box GNK Power Droid "GONK! ... GONK!"
  - droid_mouse_chirp.wav : Brisk mechanical MSE-6 Mouse Droid warble (warm mid-band, never shrill)
  - droid_jn66_scan.wav   : Serene Jedi Archives JN-66 Analysis Droid optical scan tri-tone
"""

from pathlib import Path
import wave
import numpy as np

AUDIO_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or Path(r"C:\Users\roese\Documents\Modding\order66\assets\audio"))  # build_audio.py stages generator output via ORDER66_AUDIO_OUT
SR = 44100


def write_wav_16bit_mono(path: Path, samples: np.ndarray) -> None:
    s = np.asarray(samples, dtype=np.float64)
    peak = float(np.max(np.abs(s))) if s.size else 1.0
    if peak > 1e-6:
        s = s * (0.72 / peak)
    pcm = np.clip(s * 32767.0, -32767.0, 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"Wrote {path.name}: {len(pcm) / SR:.2f}s")


def lowpass_1pole(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    rc = 1.0 / (2.0 * np.pi * cutoff_hz)
    dt = 1.0 / SR
    a = dt / (rc + dt)
    out = np.empty_like(x)
    y = 0.0
    for i in range(len(x)):
        y += a * (x[i] - y)
        out[i] = y
    return out


def make_gonk() -> np.ndarray:
    """Two-syllable hollow metallic box vocalization: deep bass 'GONK ... GONK'."""
    dur = 0.92
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float64)

    def add_syllable(t0: float, length: float, f0: float, f1: float) -> None:
        i0 = int(t0 * SR)
        m = int(length * SR)
        if i0 + m > n:
            m = n - i0
        t = np.linspace(0.0, length, m, endpoint=False)
        # Pitch dips slightly as the chassis bellows compress
        freq = f0 + (f1 - f0) * (t / length) ** 0.85
        phase = 2.0 * np.pi * np.cumsum(freq) / SR
        # Saw/pulse-like nasal brass buzz passed through hollow resonant box formants
        raw = (
            1.00 * np.sin(phase)
            + 0.72 * np.sin(2.0 * phase + 0.3)
            + 0.58 * np.sin(3.0 * phase + 0.7)
            + 0.44 * np.sin(4.0 * phase + 1.1)
            + 0.28 * np.sin(5.0 * phase)
        )
        # Nasal formant modulation around ~310 Hz & ~540 Hz (boxy horn quality)
        formant = 0.55 * np.sin(2.0 * np.pi * 315.0 * t + 0.8 * np.sin(phase)) + 0.25 * np.sin(2.0 * np.pi * 520.0 * t)
        # Envelope: punchy mechanical attack, full body, soft drop-off
        att = np.clip(t / 0.016, 0.0, 1.0)
        rel = np.clip((length - t) / 0.075, 0.0, 1.0) ** 1.4
        env = att * rel
        # Mechanical foot/relay thump on onset
        thump = 0.32 * np.sin(2.0 * np.pi * 62.0 * t) * np.exp(-t * 28.0)
        sig = (raw * 0.65 + formant * 0.45) * env + thump
        sig = lowpass_1pole(sig, 820.0)
        out[i0 : i0 + m] += sig

    add_syllable(0.02, 0.30, 96.0, 82.0)
    add_syllable(0.44, 0.36, 86.0, 72.0)
    return out


def make_mouse_chirp() -> np.ndarray:
    """Brisk MSE-6 Mouse Droid startled mechanical warble (kept warm below 1.5 kHz)."""
    dur = 0.68
    n = int(SR * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)
    out = np.zeros(n, dtype=np.float64)

    # 4 rapid expressive mechanical chirps (rise-fall-rise-zip)
    notes = [
        (0.01, 0.11, 440.0, 780.0),
        (0.14, 0.10, 690.0, 480.0),
        (0.26, 0.13, 520.0, 920.0),
        (0.42, 0.18, 860.0, 560.0),
    ]
    for t0, ln, fa, fb in notes:
        i0 = int(t0 * SR)
        m = min(int(ln * SR), n - i0)
        tl = np.linspace(0.0, ln, m, endpoint=False)
        u = tl / ln
        # Fast expressive vibrato + pitch sweep
        freq = fa + (fb - fa) * (u ** 0.9) + 42.0 * np.sin(2.0 * np.pi * 34.0 * tl)
        ph = 2.0 * np.pi * np.cumsum(freq) / SR
        tone = np.sin(ph) + 0.32 * np.sin(2.0 * ph) + 0.12 * np.sin(3.0 * ph)
        env = np.sin(np.pi * u) ** 0.75
        out[i0 : i0 + m] += tone * env * 0.85

    # Subtle tiny electric wheel drive buzz underneath
    wheel = 0.08 * np.sin(2.0 * np.pi * 155.0 * t) * np.exp(-np.abs(t - 0.34) * 3.2)
    out = lowpass_1pole(out + wheel, 1450.0)
    return out


def make_jn66_scan() -> np.ndarray:
    """Calm, warm Episode II Jedi Archives JN-66 Analysis Droid scanning tri-tone."""
    dur = 0.86
    n = int(SR * dur)
    out = np.zeros(n, dtype=np.float64)

    pulses = [
        (0.03, 0.20, 260.0, 290.0),
        (0.27, 0.22, 348.0, 340.0),
        (0.53, 0.26, 295.0, 262.0),
    ]
    for t0, ln, fa, fb in pulses:
        i0 = int(t0 * SR)
        m = min(int(ln * SR), n - i0)
        tl = np.linspace(0.0, ln, m, endpoint=False)
        u = tl / ln
        freq = fa + (fb - fa) * u + 4.5 * np.sin(2.0 * np.pi * 12.0 * tl)
        ph = 2.0 * np.pi * np.cumsum(freq) / SR
        # Pure archival crystal-bell + soft low hover motor
        sig = 0.78 * np.sin(ph) + 0.22 * np.sin(2.0 * ph) + 0.14 * np.sin(2.0 * np.pi * 112.0 * tl)
        env = np.sin(np.pi * u) ** 1.15
        out[i0 : i0 + m] += sig * env

    return lowpass_1pole(out, 1100.0)


if __name__ == "__main__":
    write_wav_16bit_mono(AUDIO_DIR / "droid_gonk.wav", make_gonk())
    write_wav_16bit_mono(AUDIO_DIR / "droid_mouse_chirp.wav", make_mouse_chirp())
    write_wav_16bit_mono(AUDIO_DIR / "droid_jn66_scan.wav", make_jn66_scan())
