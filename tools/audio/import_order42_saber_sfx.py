"""Convert authentic lightsaber SFX from Order 42 (FotG Audio) to 44.1 kHz 16-bit mono WAVs.

Run with Blender 5.3 bundled Python (which includes the `aud` decoder + `numpy`):
    "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python tools/audio/import_order42_saber_sfx.py
"""

from __future__ import annotations

import os
import sys
import wave
from pathlib import Path

import aud
import numpy as np

SRC_DIR = Path(r"C:\Users\roese\Documents\order42\dist\assets\fotg\sfx")
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")  # build_audio.py stages generator output via ORDER66_AUDIO_OUT
TARGET_SR = 44100


def decode_mono(src_path: Path, target_sr: int = TARGET_SR) -> np.ndarray:
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing source audio: {src_path}")
    snd = aud.Sound(str(src_path))
    snd = snd.resample(target_sr, False)
    data = np.asarray(snd.data(), dtype=np.float32)
    if data.ndim == 2:
        mono = data.mean(axis=1)
    else:
        mono = data.reshape(-1)
    if mono.size == 0:
        raise ValueError(f"Decoded empty audio from {src_path}")
    return mono


def trim_silence(samples: np.ndarray, thresh: float = 0.004, pad_ms: float = 8.0, sr: int = TARGET_SR) -> np.ndarray:
    active = np.flatnonzero(np.abs(samples) > thresh)
    if active.size == 0:
        return samples
    pad = int(sr * pad_ms / 1000.0)
    start = max(0, int(active[0]) - pad)
    end = min(samples.size, int(active[-1]) + pad + 1)
    return samples[start:end].copy()


def normalize_peak(samples: np.ndarray, peak_db: float = -1.5) -> np.ndarray:
    peak = float(np.max(np.abs(samples)))
    if peak < 1e-6:
        return samples
    target = float(10.0 ** (peak_db / 20.0))
    return samples * (target / peak)


def apply_edge_fades(samples: np.ndarray, fade_in_ms: float = 4.0, fade_out_ms: float = 18.0, sr: int = TARGET_SR) -> np.ndarray:
    out = samples.copy()
    fi = min(int(sr * fade_in_ms / 1000.0), out.size // 4)
    fo = min(int(sr * fade_out_ms / 1000.0), out.size // 3)
    if fi > 1:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 1:
        out[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return out


def make_seamless_loop(samples: np.ndarray, crossfade_ms: float = 150.0, sr: int = TARGET_SR) -> np.ndarray:
    xf = int(sr * crossfade_ms / 1000.0)
    # Trim extra MP3 leading/trailing padding so loop body stays dense and steady.
    trimmed = trim_silence(samples, thresh=0.01, pad_ms=0.0, sr=sr)
    if trimmed.size > sr * 1.2:
        # Also drop tiny 20ms ramp regions at start/end before overlapping.
        edge = int(sr * 0.04)
        trimmed = trimmed[edge:-edge]
    if trimmed.size <= xf * 3:
        raise ValueError(f"Hum clip too short for {crossfade_ms} ms loop crossfade: {trimmed.size} samples")
    body = trimmed[:-xf].copy()
    tail = trimmed[-xf:]
    theta = np.linspace(0.0, np.pi * 0.5, xf, dtype=np.float32)
    fade_in = np.sin(theta)
    fade_out = np.cos(theta)
    # Equal-power overlap-add: wrap tail onto the beginning of body.
    body[:xf] = body[:xf] * fade_in + tail * fade_out
    return body


def resample_pitch(samples: np.ndarray, ratio: float) -> np.ndarray:
    if abs(ratio - 1.0) < 1e-4:
        return samples
    new_len = max(1, int(round(samples.size / ratio)))
    x_old = np.linspace(0.0, 1.0, samples.size, dtype=np.float32)
    x_new = np.linspace(0.0, 1.0, new_len, dtype=np.float32)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def remove_dc(samples: np.ndarray) -> np.ndarray:
    if samples.size == 0:
        return samples
    return samples - float(np.mean(samples))


def slice_window(samples: np.ndarray, start_sec: float = 0.0, end_sec: float = 0.0, sr: int = TARGET_SR) -> np.ndarray:
    s0 = max(0, int(round(start_sec * sr))) if start_sec > 0.0 else 0
    s1 = min(samples.size, int(round(end_sec * sr))) if end_sec > 0.0 else samples.size
    if s1 <= s0:
        return samples
    return samples[s0:s1].copy()


def write_wav_mono16(path: Path, samples: np.ndarray, sr: int = TARGET_SR) -> None:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def main() -> int:
    if not SRC_DIR.is_dir():
        print(f"ERROR: Source directory missing: {SRC_DIR}", file=sys.stderr)
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Seamless looping saber hum (150 ms equal-power overlap-add)
    hum_raw = decode_mono(SRC_DIR / "saber_hum.mp3")
    hum_loop = make_seamless_loop(hum_raw, crossfade_ms=150.0)
    hum_loop = normalize_peak(hum_loop, peak_db=-3.0)
    write_wav_mono16(OUT_DIR / "saber_hum.wav", hum_loop)
    print(f"WROTE saber_hum.wav: {hum_loop.size} frames ({hum_loop.size / TARGET_SR:.2f}s)")

    # 2. One-shot lightsaber SFX mapping
    #    NOTE: saber_swing2.mp3 in FotG is near-silent (rms=0.002) with a 1720 Hz electronic blip;
    #    saber_swing4.mp3 is a 100% pure, blip-free Star Wars lightsaber Doppler whoosh!
    #    Tuple: (src_name, dst_name, peak_db, pitch_ratio, start_sec, end_sec)
    oneshots = [
        ("saber_ignite.mp3", "saber_ignite.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_ignite2.mp3", "saber_ignite_2.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_retract.mp3", "saber_retract.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_retract2.mp3", "saber_retract_2.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_swing4.mp3", "saber_swing_light.wav", -1.5, 1.0, 0.18, 0.88),
        ("saber_swing3.mp3", "saber_swing_light_2.wav", -1.5, 1.06, 0.05, 0.82),
        ("saber_swing.mp3", "saber_swing_heavy.wav", -1.2, 1.0, 0.04, 1.25),
        ("saber_swing3.mp3", "saber_swing_heavy_2.wav", -1.2, 0.88, 0.02, 0.94),
        ("saber_clash.mp3", "saber_clash_1.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_clash2.mp3", "saber_clash_2.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_clash3.mp3", "saber_clash_3.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_clash3.mp3", "saber_clash_4.wav", -1.5, 0.91, 0.0, 0.0),
        ("saber_clash2.mp3", "saber_hit.wav", -1.2, 1.06, 0.0, 0.42),
        ("saber_deflect.mp3", "blaster_deflect.wav", -1.5, 1.0, 0.0, 0.0),
        ("saber_deflect2.mp3", "blaster_deflect_perfect.wav", -1.0, 1.0, 0.0, 0.0),
        ("r2d2.wav", "droid_r2_chirp.wav", -3.0, 1.0, 0.0, 0.0),
        ("r5.wav", "droid_r5_chirp.wav", -3.0, 1.0, 0.0, 0.0),
    ]

    for src_name, dst_name, peak_db, pitch_ratio, start_sec, end_sec in oneshots:
        raw = remove_dc(decode_mono(SRC_DIR / src_name))
        if start_sec > 0.0 or end_sec > 0.0:
            s = slice_window(raw, start_sec, end_sec)
        else:
            s = trim_silence(raw, thresh=0.004, pad_ms=8.0)
        s = resample_pitch(s, pitch_ratio)
        s = apply_edge_fades(s, fade_in_ms=10.0 if "swing" in dst_name else 3.0, fade_out_ms=35.0 if "swing" in dst_name else 20.0)
        s = normalize_peak(s, peak_db=peak_db)
        out_path = OUT_DIR / dst_name
        write_wav_mono16(out_path, s)
        print(f"WROTE {dst_name}: {s.size} frames ({s.size / TARGET_SR:.2f}s) from {src_name}")

    # 3. Ensure saber_scrape_loop.wav has smooth zero-crossed loop edges (no click/blip on wall graze)
    scrape_path = OUT_DIR / "saber_scrape_loop.wav"
    if scrape_path.is_file():
        with wave.open(str(scrape_path), "rb") as wf:
            ch, sw, sr_s, nf = wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getnframes()
            raw_s = np.frombuffer(wf.readframes(nf), dtype="<i2").astype(np.float32) / 32768.0
            if ch > 1:
                raw_s = raw_s.reshape(-1, ch).mean(axis=1)
        if raw_s.size > int(sr_s * 0.25):
            raw_s = remove_dc(raw_s)
            xf = int(sr_s * 0.08)
            body = raw_s[:-xf].copy()
            tail = raw_s[-xf:]
            theta = np.linspace(0.0, np.pi * 0.5, xf, dtype=np.float32)
            body[:xf] = body[:xf] * np.sin(theta) + tail * np.cos(theta)
            body = apply_edge_fades(body, fade_in_ms=8.0, fade_out_ms=8.0, sr=sr_s)
            write_wav_mono16(scrape_path, body, sr=sr_s)
            print(f"SMOOTHED saber_scrape_loop.wav: {body.size} frames ({body.size / sr_s:.2f}s)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
