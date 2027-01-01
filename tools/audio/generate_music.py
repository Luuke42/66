"""Synthesize an original, seamless 24-second dark cinematic ambient theme WAV.

Evokes a somber nocturnal Coruscant Temple atmosphere (low cello/sub drone +
slow dark minor orchestral pad + distant resonant brass swells). Zero external
assets or dependencies; runs inside Blender's Python 3.13.
"""

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100
DURATION = 24.0
OUT_PATH = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or r"C:\Users\roese\Documents\Modding\order66\assets\audio") / "temple_ambient_theme.wav"  # staged via ORDER66_AUDIO_OUT


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def chord_freqs(t: float) -> tuple[float, ...]:
    # Slow 6-second harmonic progression in D minor: Dm -> Bb -> Gm -> A(sus4/m)
    idx = int(t // 6.0) % 4
    if idx == 0:
        return (73.42, 110.00, 146.83, 174.61, 220.00)  # D2, A2, D3, F3, A3
    if idx == 1:
        return (58.27, 116.54, 146.83, 174.61, 233.08)  # Bb1, Bb2, D3, F3, Bb3
    if idx == 2:
        return (98.00, 116.54, 146.83, 196.00, 233.08)  # G2, Bb2, D3, G3, Bb3
    return (55.00, 110.00, 146.83, 164.81, 220.00)      # A1, A2, D3, E3, A3


def main() -> None:
    n = int(SAMPLE_RATE * DURATION)
    raw = [0.0] * n
    phases = [0.0] * 5
    drone_p1 = 0.0
    drone_p2 = 0.0
    pulse_p = 0.0

    for i in range(n):
        t = i / SAMPLE_RATE
        local_t = t % 6.0
        # Gentle cross-swell per 6-second chord bar
        swell = 0.55 + 0.45 * math.sin(math.pi * (local_t / 6.0)) ** 0.85

        # Subtle sub-octave temple drone (D1/D2)
        drone_p1 += 2.0 * math.pi * 36.71 / SAMPLE_RATE
        drone_p2 += 2.0 * math.pi * 73.42 / SAMPLE_RATE
        drone = 0.28 * math.sin(drone_p1) + 0.14 * math.sin(drone_p2)

        # Distant low brass/choir fifth pulse
        pulse_env = 0.5 + 0.5 * math.sin(2.0 * math.pi * (t / 12.0))
        pulse_p += 2.0 * math.pi * 110.0 / SAMPLE_RATE
        fifth = 0.08 * (math.sin(pulse_p) + 0.35 * math.sin(pulse_p * 2.0)) * pulse_env

        # Slow bowed minor pad
        freqs = chord_freqs(t)
        pad = 0.0
        for v, f in enumerate(freqs):
            detune = 1.0 + (v - 2) * 0.0018
            phases[v] += 2.0 * math.pi * f * detune / SAMPLE_RATE
            pad += math.sin(phases[v]) + 0.28 * math.sin(phases[v] * 2.0)
        pad = (pad / len(freqs)) * 0.36 * swell

        # Soft 1.2s loop-boundary cross-taper so looping clicks are impossible
        fade = 1.0
        if t < 1.2:
            fade = smoothstep(0.0, 1.2, t)
        elif t > DURATION - 1.2:
            fade = smoothstep(DURATION, DURATION - 1.2, t)

        raw[i] = (drone + fifth + pad) * (0.35 + 0.65 * fade)

    # One-pole smoothing filter for warm cinematic dark-hall timbre
    out = []
    lp = 0.0
    alpha = 0.065
    for x in raw:
        lp += alpha * (x - lp)
        out.append(math.tanh(lp * 1.45) * 0.72)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT_PATH), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in out:
            frames += struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767.0))
        wf.writeframes(frames)

    mb = OUT_PATH.stat().st_size / (1024.0 * 1024.0)
    print(f"[MUSIC] Saved {OUT_PATH.name} ({DURATION:.1f}s, {mb:.2f} MB)")


if __name__ == "__main__":
    main()
