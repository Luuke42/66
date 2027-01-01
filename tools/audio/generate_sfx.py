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
OUT_DIR = Path(__import__("os").environ.get("ORDER66_AUDIO_OUT") or Path(r"C:\Users\roese\Documents\Modding\order66\assets\audio"))  # build_audio.py stages generator output via ORDER66_AUDIO_OUT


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


def gen_blaster_dc17() -> None:
    """Crisp Clone Wars DC-17 Republic sidearm pistol blast: higher-pitched, snappier downward chirp."""
    dur = 0.26
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(117)
    noise = lowpass([rng.uniform(-1.0, 1.0) for _ in range(n)], 0.58)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        f = 2480.0 * math.exp(-t * 27.5) + 215.0
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        env = math.exp(-t * 16.0) * min(1.0, t / 0.0015)
        chirp = math.sin(phase) * 0.62 + math.sin(phase * 1.98) * 0.26 + math.sin(phase * 0.5) * 0.14
        snap = noise[i] * 0.68 * math.exp(-t * 38.0)
        punch = math.sin(2.0 * math.pi * 165.0 * t) * math.exp(-t * 44.0) * 0.36
        out.append(math.tanh((chirp + snap + punch) * 1.32) * env * 0.76)
    write_wav("blaster_dc17", out)


def gen_weapon_swap() -> None:
    """Tactile two-stage Republic holster unsnap + magnetic back-sling lock click."""
    dur = 0.22
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(417)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    metal = _biquad_bandpass(raw, 2600.0, 2.2)
    body = lowpass(raw, 0.18)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        # Stage 1: holster leather/polymer release click at t=0.01s
        c1 = math.exp(-abs(t - 0.015) * 95.0) * (metal[i] * 1.8 + math.sin(2.0 * math.pi * 1120.0 * t) * 0.35)
        # Stage 2: metallic slide/receiver lock-in snap at t=0.115s
        c2 = math.exp(-max(0.0, t - 0.11) * 58.0) * (1.0 if t >= 0.105 else 0.0) * (
            metal[i] * 2.1 + math.sin(2.0 * math.pi * 1840.0 * t) * 0.42 + body[i] * 0.65
        )
        # Subtle armor cloth brush between stages
        brush = body[i] * 0.28 * math.sin(min(1.0, t / dur) * math.pi)
        out.append(math.tanh((c1 + c2 + brush) * 1.25) * 0.68)
    write_wav("weapon_swap", out)


def gen_blaster_overheat() -> None:
    """Battlefront II (2017) blaster overheat: thermal alarm whine + pressurized steam vent hiss."""
    dur = 0.82
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(501)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    steam = _biquad_bandpass(raw, 3400.0, 0.85)
    body = lowpass(raw, 0.14)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        # Falling thermal warning sweep + pressurized barrel steam hiss
        f = 1620.0 * math.exp(-t * 2.8) + 420.0
        phase += 2.0 * math.pi * f / SAMPLE_RATE
        whine = math.sin(phase) * 0.36 * math.exp(-t * 3.8) * min(1.0, t / 0.01)
        hiss_env = min(1.0, t / 0.025) * math.exp(-t * 3.2)
        hiss = (steam[i] * 2.1 + body[i] * 0.35) * hiss_env
        clunk = math.sin(2.0 * math.pi * 190.0 * t) * math.exp(-t * 36.0) * 0.55
        out.append(math.tanh((whine + hiss + clunk) * 1.2) * 0.78)
    write_wav("blaster_overheat", out)


def gen_blaster_cool_success() -> None:
    """Battlefront II (2017) Blue Zone active cooling flush: crisp metallic vent snap + cool chime."""
    dur = 0.32
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(502)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air = _biquad_bandpass(raw, 4200.0, 1.2)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        snap = air[i] * 2.2 * math.exp(-t * 24.0)
        chime = (
            math.sin(2.0 * math.pi * 880.0 * t) * 0.45
            + math.sin(2.0 * math.pi * 1320.0 * t) * 0.35 * (1.0 if t > 0.04 else 0.0)
        ) * math.exp(-t * 10.5) * min(1.0, t / 0.004)
        out.append(math.tanh((snap + chime) * 1.25) * 0.78)
    write_wav("blaster_cool_success", out)


def gen_blaster_super_cool() -> None:
    """Battlefront II (2017) Gold Zone super-cooling overcharge: radiant rising harmonic lock-in."""
    dur = 0.55
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(503)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air = _biquad_bandpass(raw, 4800.0, 1.4)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        burst = air[i] * 1.8 * math.exp(-t * 18.0)
        # Rising heroic triad (A5 -> C#6 -> E6) shimmer
        n1 = math.sin(2.0 * math.pi * 880.0 * t) * math.exp(-t * 6.5) * 0.42
        n2 = (math.sin(2.0 * math.pi * 1108.73 * t) * math.exp(-max(0.0, t - 0.055) * 6.0) * 0.44) if t >= 0.055 else 0.0
        n3 = (math.sin(2.0 * math.pi * 1318.51 * t) * math.exp(-max(0.0, t - 0.11) * 5.2) * 0.48) if t >= 0.11 else 0.0
        shimmer = math.sin(2.0 * math.pi * 2637.0 * t) * math.exp(-max(0.0, t - 0.11) * 7.5) * 0.18 if t >= 0.11 else 0.0
        out.append(math.tanh((burst + n1 + n2 + n3 + shimmer) * 1.2) * 0.82)
    write_wav("blaster_super_cool", out)


def gen_blaster_cool_fail() -> None:
    """Battlefront II (2017) mistimed active cooling failure: mechanical jam clunk + low buzz."""
    dur = 0.28
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(504)
    raw = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    grit = _biquad_bandpass(raw, 900.0, 1.8)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 11.0) * min(1.0, t / 0.004)
        buzz = (
            math.sin(2.0 * math.pi * 185.0 * t) * 0.55
            + math.sin(2.0 * math.pi * 142.0 * t) * 0.45
            + grit[i] * 1.2 * math.exp(-t * 28.0)
        )
        out.append(math.tanh(buzz * 1.45) * env * 0.78)
    write_wav("blaster_cool_fail", out)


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


def _biquad_bandpass(samples: list[float], center_hz: float, q: float) -> list[float]:
    """RBJ constant-skirt band-pass biquad (stdlib only)."""
    w0 = 2.0 * math.pi * center_hz / SAMPLE_RATE
    alpha = math.sin(w0) / (2.0 * q)
    cw = math.cos(w0)
    b0, b1, b2 = alpha, 0.0, -alpha
    a0, a1, a2 = 1.0 + alpha, -2.0 * cw, 1.0 - alpha
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    out = []
    x1 = x2 = y1 = y2 = 0.0
    for x in samples:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1 = x1, x
        y2, y1 = y1, y
        out.append(y)
    return out


def gen_saber_clash(index: int) -> None:
    """Cinematic blade-on-blade clash: plasma crack transient, inharmonic metallic ring,
    pitch-dropping hum bloom and a crackling sizzle tail. Four seeded variants."""
    dur = 0.82
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(9100 + index * 17)
    pitch = (0.92, 1.0, 1.07, 0.97)[(index - 1) % 4]
    white = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    crack_band = _biquad_bandpass(white, 2600.0 * pitch, 0.9)
    sizzle_band = _biquad_bandpass(white, 5200.0 * pitch, 1.6)
    low_noise = lowpass(white, 0.05)
    partials = [
        (612.0, 0.34, 9.0),
        (1187.0, 0.26, 11.0),
        (1733.0, 0.18, 14.0),
        (2459.0, 0.12, 18.0),
        (3311.0, 0.07, 24.0),
    ]
    crackle_env = 0.0
    out = []
    hum_phase = 0.0
    for i in range(n):
        t = i / SAMPLE_RATE
        attack = min(1.0, t / 0.0015)
        # 1) Broadband plasma crack (very short, bright).
        crack = crack_band[i] * 3.2 * math.exp(-t * 42.0)
        # 2) Inharmonic metallic ring (sabers "lock" with a resonant shimmer).
        ring = 0.0
        for f, a, d in partials:
            ring += a * math.sin(2.0 * math.pi * f * pitch * t + f * 0.001) * math.exp(-t * d)
        # 3) Heavy hum bloom dropping in pitch (the two blades' fields interfering).
        hum_f = (148.0 * pitch) * (0.62 + 0.38 * math.exp(-t * 9.0))
        hum_phase += 2.0 * math.pi * hum_f / SAMPLE_RATE
        hum = (math.sin(hum_phase) + 0.45 * math.sin(hum_phase * 2.03) + 0.22 * math.sin(hum_phase * 3.01))
        hum *= math.exp(-t * 5.5) * 0.55
        # 4) Randomised crackle pops that thin out over the tail.
        if rng.random() < 0.012 * math.exp(-t * 3.0):
            crackle_env = rng.uniform(0.5, 1.0)
        crackle_env *= 0.9965
        sizzle = sizzle_band[i] * crackle_env * 2.4 * math.exp(-t * 4.0)
        thump = low_noise[i] * 2.2 * math.exp(-t * 18.0)
        s = crack + ring + hum + sizzle + thump
        out.append(math.tanh(s * 1.35) * attack * 0.86)
    # Final gentle fade to avoid clicks at the end.
    fade = int(SAMPLE_RATE * 0.03)
    for k in range(fade):
        out[n - fade + k] *= 1.0 - (k / fade)
    write_wav(f"saber_clash_{index}", out)


def gen_saber_scrape_loop() -> None:
    """Seamless loop of a blade grinding along stone/metal: buzzing modulated hum,
    molten sizzle band and irregular spark crackle. Tail is cross-faded into the head."""
    loop_dur = 1.6
    xfade_dur = 0.18
    n = int(SAMPLE_RATE * loop_dur)
    xf = int(SAMPLE_RATE * xfade_dur)
    total = n + xf
    rng = random.Random(7331)
    white = [rng.uniform(-1.0, 1.0) for _ in range(total)]
    sizzle = _biquad_bandpass(white, 3900.0, 1.1)
    grind = _biquad_bandpass(white, 820.0, 2.4)
    raw = []
    crackle = 0.0
    for i in range(total):
        t = i / SAMPLE_RATE
        # Buzzing hum rubbing against the surface (slow wobble + 31 Hz roughness).
        wobble = 1.0 + 0.06 * math.sin(2.0 * math.pi * 1.25 * t)
        f = 118.0 * wobble
        buzz = (
            math.sin(2.0 * math.pi * f * t)
            + 0.6 * math.sin(2.0 * math.pi * f * 2.0 * t)
            + 0.3 * math.sin(2.0 * math.pi * f * 3.0 * t)
        ) * (0.75 + 0.25 * math.sin(2.0 * math.pi * 31.0 * t))
        if rng.random() < 0.004:
            crackle = rng.uniform(0.6, 1.0)
        crackle *= 0.9975
        s = buzz * 0.42 + sizzle[i] * (0.9 + crackle * 2.2) + grind[i] * 1.4
        raw.append(math.tanh(s * 1.2) * 0.62)
    out = raw[:n]
    # Equal-power cross-fade of the extra tail into the loop head for a click-free loop point.
    for k in range(xf):
        u = k / xf
        a = math.cos(u * math.pi * 0.5)
        b = math.sin(u * math.pi * 0.5)
        out[k] = raw[n + k] * a + raw[k] * b
    write_wav("saber_scrape_loop", out)


def main() -> None:
    import sys

    if "--cooling-only" in sys.argv:
        gen_blaster_overheat()
        gen_blaster_cool_success()
        gen_blaster_super_cool()
        gen_blaster_cool_fail()
        print("[DONE] Battlefront II (2017) overheat & active-cooling SFX generated.")
        return
    if "--sidearm-only" in sys.argv:
        gen_blaster_dc17()
        gen_weapon_swap()
        print("[DONE] DC-17 sidearm + weapon swap SFX generated.")
        return
    if "--combat-only" in sys.argv:
        # Regenerate only the v1.4.0 saber clash / scrape assets (keeps existing WAVs byte-identical).
        for idx in range(1, 5):
            gen_saber_clash(idx)
        gen_saber_scrape_loop()
        print("[DONE] Saber clash + scrape SFX generated.")
        return
    gen_saber_hum()
    gen_saber_ignite()
    gen_saber_retract()
    gen_saber_swing("saber_swing_light", 0.32, 96.0, 162.0, 0.68)
    gen_saber_swing("saber_swing_heavy", 0.52, 82.0, 195.0, 0.80)
    gen_saber_hit()
    gen_blaster_dc15s()
    gen_blaster_dc17()
    gen_weapon_swap()
    gen_blaster_overheat()
    gen_blaster_cool_success()
    gen_blaster_super_cool()
    gen_blaster_cool_fail()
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
    for idx in range(1, 5):
        gen_saber_clash(idx)
    gen_saber_scrape_loop()
    print("[DONE] All procedural SFX generated.")


if __name__ == "__main__":
    main()
