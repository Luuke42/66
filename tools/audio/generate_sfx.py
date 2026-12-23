"""Synthesize crisp, cinema-inspired procedural SFX WAV assets for Order 66.

Uses pure Python stdlib (math, random, struct, wave) inside Blender's Python 3.13.
Outputs 44.1 kHz 16-bit mono WAV files into assets/audio/.
"""

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100
OUT_DIR = Path(r"C:\Users\roese\Documents\Modding\order66\assets\audio")


def clamp16(v: float) -> int:
    return int(max(-1.0, min(1.0, v)) * 32767.0)


def write_wav(name: str, samples: list[float]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            frames += struct.pack("<h", clamp16(s))
        wf.writeframes(frames)
    print(f"[SFX] {path.name} ({len(samples)/SAMPLE_RATE:.2f}s)")


def lowpass(samples: list[float], alpha: float) -> list[float]:
    out = []
    y = 0.0
    for x in samples:
        y += alpha * (x - y)
        out.append(y)
    return out


def gen_saber_hum() -> None:
    dur = 2.0
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        # Loopable fundamental 94 Hz + slight beating detune + harmonic grit
        w = (
            0.42 * math.sin(2.0 * math.pi * 94.0 * t)
            + 0.28 * math.sin(2.0 * math.pi * 95.5 * t)
            + 0.16 * math.sin(2.0 * math.pi * 188.0 * t)
            + 0.09 * math.sin(2.0 * math.pi * 282.0 * t)
            + 0.05 * math.sin(2.0 * math.pi * 376.0 * t)
        )
        out.append(math.tanh(w * 1.45) * 0.42)
    write_wav("saber_hum", out)


def gen_saber_ignite() -> None:
    dur = 0.95
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(42)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.28)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        # Snap-hiss + rising plasma harmonic bloom
        snap_env = math.exp(-t * 14.0) * min(1.0, t / 0.008)
        hum_env = min(1.0, t / 0.18) * math.exp(-max(0.0, t - 0.35) * 2.1)
        freq = 62.0 + 48.0 * (1.0 - math.exp(-t * 7.5))
        tone = math.sin(2.0 * math.pi * freq * t) + 0.55 * math.sin(2.0 * math.pi * freq * 2.0 * t)
        snap = noise[i] * 1.55 * snap_env
        out.append(math.tanh((snap + tone * 0.45 * hum_env) * 1.2) * 0.72)
    write_wav("saber_ignite", out)


def gen_saber_retract() -> None:
    dur = 0.65
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(43)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.22)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = max(0.0, 1.0 - t / dur) ** 1.3
        freq = 115.0 - 70.0 * (t / dur)
        tone = math.sin(2.0 * math.pi * freq * t) + 0.4 * math.sin(2.0 * math.pi * freq * 2.1 * t)
        out.append((tone * 0.55 + noise[i] * 0.35) * env * 0.65)
    write_wav("saber_retract", out)


def gen_saber_swing(name: str, dur: float, base_f: float, peak_f: float, vol: float) -> None:
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(hash(name) & 0xFFFF)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.14)
    out = []
    phase = 0.0
    for i in range(n):
        u = i / n
        arc = math.sin(math.pi * u) ** 1.4
        f = base_f + (peak_f - base_f) * arc
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        body = math.sin(phase) * 0.55 + math.sin(phase * 2.02) * 0.3 + math.sin(phase * 3.0) * 0.12
        out.append(math.tanh((body + noise[i] * 0.42) * 1.4) * arc * vol)
    write_wav(name, out)


def gen_saber_hit() -> None:
    dur = 0.32
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(7)
    noise = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 16.0)
        crack = noise[i] * math.exp(-t * 26.0)
        sizzle = math.sin(2.0 * math.pi * (140.0 + 380.0 * math.exp(-t * 30.0)) * t)
        out.append(math.tanh((crack * 0.8 + sizzle * 0.65) * 1.5) * env * 0.78)
    write_wav("saber_hit", out)


def gen_blaster_dc15s() -> None:
    dur = 0.34
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(101)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.45)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        # Classic Republic DC-15S downward laser chirp + sharp percussive snap
        f = 1850.0 * math.exp(-t * 21.0) + 140.0
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        env = math.exp(-t * 12.5) * min(1.0, t / 0.002)
        chirp = math.sin(phase) * 0.65 + math.sin(phase * 1.5) * 0.28
        thump = math.sin(2.0 * math.pi * 110.0 * t) * math.exp(-t * 34.0) * 0.5
        out.append(math.tanh((chirp + noise[i] * 0.55 * math.exp(-t * 28.0) + thump) * 1.35) * env * 0.78)
    write_wav("blaster_dc15s", out)


def gen_deflect(name: str, perfect: bool) -> None:
    dur = 0.46 if perfect else 0.28
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(202 if perfect else 203)
    noise = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * (8.5 if perfect else 14.0))
        if perfect:
            # Resonant bell-like saber snap + heroic upward harmonic ping
            f1 = 880.0 + 420.0 * math.exp(-t * 24.0)
            f2 = 1760.0 + 180.0 * math.exp(-t * 18.0)
            s = (
                math.sin(2.0 * math.pi * f1 * t) * 0.55
                + math.sin(2.0 * math.pi * f2 * t) * 0.35
                + math.sin(2.0 * math.pi * 240.0 * t) * math.exp(-t * 22.0) * 0.5
                + noise[i] * math.exp(-t * 48.0) * 0.75
            )
            out.append(math.tanh(s * 1.25) * env * 0.82)
        else:
            f1 = 520.0 + 700.0 * math.exp(-t * 35.0)
            s = math.sin(2.0 * math.pi * f1 * t) * 0.55 + noise[i] * math.exp(-t * 42.0) * 0.55
            out.append(math.tanh(s * 1.2) * env * 0.65)
    write_wav(name, out)


def gen_force_push_charge() -> None:
    dur = 1.2
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(301)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.08)
    out = []
    phase = 0.0
    for i in range(n):
        u = i / n
        f = 55.0 + 145.0 * (u ** 1.6)
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        env = u ** 0.7
        out.append((math.sin(phase) * 0.55 + noise[i] * 0.9) * env * 0.52)
    write_wav("force_push_charge", out)


def gen_force_push_release() -> None:
    dur = 0.85
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(302)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    low = lowpass(raw, 0.06)
    mid = lowpass(raw, 0.24)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        boom_env = math.exp(-t * 5.2) * min(1.0, t / 0.012)
        sub = math.sin(2.0 * math.pi * (82.0 * math.exp(-t * 3.8) + 28.0) * t)
        whoosh = (mid[i] - low[i]) * math.exp(-t * 4.5) * 1.25
        out.append(math.tanh((sub * 0.9 + low[i] * 1.1 + whoosh) * 1.4) * boom_env * 0.85)
    write_wav("force_push_release", out)


def gen_force_pull() -> None:
    dur = 0.62
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(303)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.14)
    out = []
    phase = 0.0
    for i in range(n):
        u = i / n
        f = 240.0 - 155.0 * u
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        env = math.sin(math.pi * u) ** 0.8
        out.append((math.sin(phase) * 0.5 + noise[i] * 0.85) * env * 0.68)
    write_wav("force_pull", out)


def gen_force_grab_loop() -> None:
    dur = 1.5
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        w = (
            0.45 * math.sin(2.0 * math.pi * 64.0 * t)
            + 0.25 * math.sin(2.0 * math.pi * 66.0 * t)
            + 0.18 * math.sin(2.0 * math.pi * 128.0 * t)
            + 0.10 * math.sin(2.0 * math.pi * 192.0 * t) * (0.5 + 0.5 * math.sin(2.0 * math.pi * 2.0 * t))
        )
        out.append(w * 0.36)
    write_wav("force_grab_loop", out)


def gen_footstep(name: str, hard: float) -> None:
    dur = 0.14
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(hash(name) & 0xFFFF)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.18 + hard * 0.2)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 36.0)
        thud = math.sin(2.0 * math.pi * (85.0 + hard * 50.0) * t) * env
        out.append((thud * 0.55 + noise[i] * 0.65 * env) * 0.52)
    write_wav(name, out)


def gen_whoosh_move(name: str, dur: float, alpha: float, vol: float) -> None:
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(hash(name) & 0xFFFF)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], alpha)
    out = []
    for i in range(n):
        u = i / n
        env = math.sin(math.pi * u) ** 1.15
        out.append(noise[i] * env * vol)
    write_wav(name, out)


def gen_fire_crackle() -> None:
    dur = 3.0
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(404)
    rumble = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.03)
    out = []
    for i in range(n):
        pop = rng.uniform(-1.0, 1.0) * 0.5 if rng.random() < 0.0018 else 0.0
        out.append(max(-1.0, min(1.0, rumble[i] * 0.55 + pop)))
    write_wav("fire_crackle", out)


def gen_stinger(name: str, freqs: list[float], dur: float) -> None:
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = min(1.0, t / 0.15) * math.exp(-t * 1.1)
        s = sum(math.sin(2.0 * math.pi * f * t) / len(freqs) for f in freqs)
        s += 0.35 * math.sin(2.0 * math.pi * freqs[0] * 0.5 * t)
        out.append(math.tanh(s * 1.2) * env * 0.65)
    write_wav(name, out)


def gen_flashlight_click() -> None:
    dur = 0.06
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(505)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        click = math.sin(2.0 * math.pi * 1650.0 * t) * math.exp(-t * 140.0)
        click += rng.uniform(-1.0, 1.0) * math.exp(-t * 220.0) * 0.5
        out.append(click * 0.5)
    write_wav("flashlight_click", out)


def main() -> None:
    gen_saber_hum()
    gen_saber_ignite()
    gen_saber_retract()
    gen_saber_swing("saber_swing_light", 0.32, 96.0, 162.0, 0.68)
    gen_saber_swing("saber_swing_heavy", 0.52, 82.0, 195.0, 0.80)
    gen_saber_hit()
    gen_blaster_dc15s()
    gen_deflect("blaster_deflect", False)
    gen_deflect("blaster_deflect_perfect", True)
    gen_force_push_charge()
    gen_force_push_release()
    gen_force_pull()
    gen_force_grab_loop()
    gen_footstep("footstep_jedi", 0.15)
    gen_footstep("footstep_trooper", 0.65)
    gen_whoosh_move("dodge_roll", 0.38, 0.16, 0.55)
    gen_whoosh_move("vault_climb", 0.42, 0.12, 0.48)
    gen_whoosh_move("melee_bash", 0.24, 0.25, 0.62)
    gen_whoosh_move("night_wind", 3.0, 0.025, 0.22)
    gen_fire_crackle()
    gen_flashlight_click()
    gen_stinger("victory_jedi", [293.66, 369.99, 440.0, 587.33], 2.6)
    gen_stinger("victory_trooper", [146.83, 174.61, 220.0, 293.66], 2.6)
    print("[DONE] All procedural SFX generated.")


if __name__ == "__main__":
    main()
