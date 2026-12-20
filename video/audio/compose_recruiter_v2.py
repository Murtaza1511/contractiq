"""Original recruiter v2 music bed: Burden of Proof.

D-centered driving cue. Distinct from Independent Check (A ostinato, 122 BPM)
and Evidence Line (piano/pad). Additive synthesis only. No samples, no covers.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
DURATION = 102.0
BPM = 128.0
BEAT = 60.0 / BPM

# Timeline anchors matching assemble_recruiter_v2.TIMELINE (on-screen seconds).
NOTICE_START = 48.5
NOTICE_END = 67.0
ARCH_START = 82.0
CLOSE_START = 96.5


def midi_hz(note: float) -> float:
    return 440.0 * (2.0 ** ((note - 69.0) / 12.0))


def envelope(n: int, attack: float, release: float, sr: int = SR) -> np.ndarray:
    env = np.ones(n, dtype=np.float64)
    a = min(n, max(1, int(attack * sr)))
    r = min(n, max(1, int(release * sr)))
    env[:a] = np.linspace(0.0, 1.0, a, endpoint=False)
    env[-r:] *= np.linspace(1.0, 0.0, r)
    return env


def add(mix: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * SR)
    if start >= mix.shape[0]:
        return
    end = min(mix.shape[0], start + sound.shape[0])
    mix[start:end] += gain * sound[: end - start]


def kick(length: float = 0.20) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = 162.0 * np.exp(-26.0 * t) + 38.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-8.4 * t)
    click = 0.28 * np.sin(2 * np.pi * 2100.0 * t) * np.exp(-82.0 * t)
    return 0.98 * (body + click) * envelope(n, 0.0015, 0.05)


def snare(length: float = 0.15, rng: np.random.Generator | None = None) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    gen = rng or np.random.default_rng(13)
    noise = gen.normal(0.0, 1.0, n)
    hp = np.zeros(n)
    hp[0] = noise[0]
    for i in range(1, n):
        hp[i] = 0.58 * (hp[i - 1] + noise[i] - noise[i - 1])
    body = 0.38 * np.sin(2 * np.pi * 205.0 * t) * np.exp(-20.0 * t)
    return 0.46 * (0.90 * hp * np.exp(-18.0 * t) + body) * envelope(n, 0.0015, 0.04)


def hat(length: float = 0.048, vel: float = 0.20, rng: np.random.Generator | None = None) -> np.ndarray:
    n = int(length * SR)
    gen = rng or np.random.default_rng(19)
    noise = gen.normal(0.0, 1.0, n)
    hp = np.zeros(n)
    for i in range(1, n):
        hp[i] = 0.30 * (hp[i - 1] + noise[i] - noise[i - 1])
    t = np.arange(n) / SR
    return vel * hp * np.exp(-54.0 * t) * envelope(n, 0.0008, 0.018)


def bass(note: float, length: float = 0.24, velocity: float = 0.74) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = (
        np.sin(2 * np.pi * freq * t)
        + 0.48 * np.sin(2 * np.pi * freq * 2.0 * t)
        + 0.10 * np.sin(2 * np.pi * freq * 3.0 * t)
    )
    click = 0.20 * np.sin(2 * np.pi * 62.0 * t) * np.exp(-40.0 * t)
    return velocity * (tone * np.exp(-7.4 * t) + click) * envelope(n, 0.003, 0.06)


def staccato(note: float, length: float = 0.095, velocity: float = 0.30) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = (
        np.sin(2 * np.pi * freq * t)
        + 0.36 * np.sin(2 * np.pi * freq * 2.02 * t)
        + 0.14 * np.sin(2 * np.pi * freq * 2.99 * t)
    )
    return velocity * tone * np.exp(-18.5 * t) * envelope(n, 0.002, 0.028)


def brass(note: float, length: float = 0.36, velocity: float = 0.32) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = np.sin(2 * np.pi * freq * t)
    for harmonic, amp, decay in ((2, 0.55, 6.2), (3, 0.28, 8.0), (5, 0.12, 10.5), (7, 0.05, 14.0)):
        tone += amp * np.sin(2 * np.pi * freq * harmonic * 1.001 * t) * np.exp(-decay * t)
    rasp = 0.035 * np.sin(2 * np.pi * freq * 1.96 * t) * np.exp(-11.0 * t)
    return velocity * (tone + rasp) * envelope(n, 0.014, 0.09)


def pulse(length: float, freq: float, amp: float = 0.04) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    squareish = np.tanh(6.0 * np.sin(2 * np.pi * freq * t))
    lfo = 0.82 + 0.18 * np.sin(2 * np.pi * 0.17 * t)
    return amp * squareish * lfo * envelope(n, 0.8, 2.4)


def stereoize(mono: np.ndarray) -> np.ndarray:
    delay = int(0.009 * SR)
    right = np.zeros_like(mono)
    right[delay:] = mono[:-delay]
    left = 0.93 * mono + 0.07 * right
    right = 0.88 * right + 0.12 * mono
    return np.stack([left, right], axis=1)


def reverb(stereo: np.ndarray) -> np.ndarray:
    out = stereo.copy()
    taps = ((0.024, 0.20), (0.041, 0.13), (0.066, 0.08), (0.097, 0.055), (0.138, 0.035))
    for delay_s, gain in taps:
        d = int(delay_s * SR)
        if d < out.shape[0]:
            out[d:] += gain * stereo[:-d] * np.array([1.0, 0.88])
    return out


def compose() -> np.ndarray:
    n = int(DURATION * SR)
    mix = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(20261221)
    kick_s = kick()
    snare_s = snare(rng=rng)
    hat_open = hat(0.062, 0.18, rng)
    hat_closed = hat(0.040, 0.13, rng)

    # Low rhythmic pulse in D, ducked under Notice.
    bed = pulse(DURATION, midi_hz(38), amp=0.032)
    duck = np.ones(n)
    duck[int(NOTICE_START * SR) : int(NOTICE_END * SR)] = 0.28
    mix += bed * duck

    # Opening brand sting: stacked D fifths, not the previous A fanfare.
    add(mix, brass(50, 0.48, 0.40), 0.08)
    add(mix, brass(57, 0.46, 0.34), 0.18)
    add(mix, brass(62, 0.62, 0.30), 0.34)
    add(mix, brass(69, 0.80, 0.24), 0.52)
    add(mix, kick_s, 0.08, gain=0.90)
    add(mix, kick_s, 0.55, gain=0.55)
    for i, note in enumerate((74, 69, 65, 62, 57, 62)):
        add(mix, staccato(note, 0.11, 0.32 - 0.025 * i), 0.92 + i * 0.088)

    beat = 0.0
    bar = 0
    while beat < DURATION - 0.18:
        in_notice = NOTICE_START <= beat < NOTICE_END
        in_open = beat < 6.0
        in_arch = beat >= ARCH_START
        in_close = beat >= CLOSE_START
        pos = bar % 4

        kick_gain = 0.0 if in_notice else (0.62 if in_open and beat < 1.6 else 1.0)
        if in_close:
            kick_gain *= 0.80
        if pos in (0, 2) and kick_gain:
            add(mix, kick_s, beat, gain=kick_gain)
            if in_arch and pos == 0:
                add(mix, kick_s, beat + BEAT * 0.5, gain=0.40)
        if not in_notice and not in_open and pos == 1:
            add(mix, kick_s, beat + BEAT * 0.5, gain=0.22)

        snare_gain = 0.0 if in_notice or beat < 2.4 else (1.18 if in_arch else 1.0)
        if pos in (1, 3) and snare_gain:
            add(mix, snare_s, beat, gain=snare_gain)

        hat_gain = 0.40 if in_notice else (0.72 if in_open else 1.0)
        add(mix, hat_closed if pos % 2 == 0 else hat_open, beat, gain=hat_gain)
        add(mix, hat_closed, beat + BEAT * 0.5, gain=(0.38 if in_notice else 0.58) * hat_gain)
        if in_arch:
            add(mix, hat_closed, beat + BEAT * 0.25, gain=0.32)
            add(mix, hat_closed, beat + BEAT * 0.75, gain=0.28)

        # Bass in D: D2 / C2 / A1 walk. Half notes only during Notice.
        if in_notice:
            if pos == 0:
                add(mix, bass(38, 0.78, 0.30), beat)
            elif pos == 2:
                add(mix, bass(33, 0.78, 0.26), beat)
        elif not in_open or beat >= 1.8:
            roots = (38, 38, 33, 36) if (bar // 4) % 2 == 0 else (38, 41, 33, 38)
            note = roots[pos]
            add(mix, bass(note, 0.22 if in_arch else 0.24, 0.74 if in_arch else 0.64), beat)
            if pos in (0, 2):
                add(mix, bass(note, 0.12, 0.28), beat + BEAT * 0.75)
            if in_arch and pos in (0, 2):
                add(mix, bass(note + 12, 0.12, 0.20), beat + BEAT * 0.5)

        # Staccato strings: D-F-A motif, sparse in Notice, 16ths in architecture.
        if in_notice:
            if pos == 0:
                add(mix, staccato(62, 0.16, 0.11), beat)
                add(mix, staccato(65, 0.14, 0.09), beat + BEAT * 0.5)
            elif pos == 2:
                add(mix, staccato(69, 0.16, 0.10), beat)
        else:
            pattern_a = (62, 65, 69, 65)
            pattern_b = (64, 67, 69, 72)
            notes = pattern_a if (bar // 2) % 2 == 0 else pattern_b
            add(mix, staccato(notes[pos], 0.095, 0.24 if in_arch else 0.19), beat)
            add(mix, staccato(notes[pos] + 7, 0.08, 0.13 if in_arch else 0.10), beat + BEAT * 0.5)
            if in_arch:
                add(mix, staccato(notes[pos] + 12, 0.07, 0.08), beat + BEAT * 0.25)

        beat += BEAT
        bar += 1

    accents = [
        (6.0, (50, 57, 62)),
        (10.5, (45, 52, 57)),
        (18.5, (50, 57, 62)),
        (26.0, (48, 55, 60)),
        (34.0, (50, 57, 65)),
        (67.0, (48, 55, 60)),
        (75.0, (50, 57, 62)),
        (82.0, (45, 52, 57, 64)),
        (89.0, (50, 57, 62, 69)),
        (96.5, (50, 57, 62, 74)),
        (99.2, (45, 52, 57)),
        (100.4, (38, 50, 57, 62)),
    ]
    for start, chord in accents:
        for i, note in enumerate(chord):
            add(mix, brass(note, 0.38, 0.21 - 0.028 * i), start + i * 0.030)

    # Closing resolution: D major lift (F#), not a fade-out pad.
    add(mix, brass(66, 2.2, 0.14), 99.6)
    add(mix, brass(62, 2.4, 0.12), 99.7)
    add(mix, brass(57, 2.6, 0.13), 99.8)
    add(mix, bass(26, 2.0, 0.28), 99.9)

    stereo = reverb(stereoize(mix))
    fade = np.ones(n)
    fade[: int(0.55 * SR)] = np.linspace(0.0, 1.0, int(0.55 * SR))
    fade[int(99.0 * SR) :] = np.linspace(1.0, 0.0, n - int(99.0 * SR))
    stereo *= fade[:, None]
    peak = np.max(np.abs(stereo)) or 1.0
    stereo = 0.42 * stereo / peak
    return np.clip(stereo, -1.0, 1.0)


def write_wav(path: Path, stereo: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(stereo * 32767.0), -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dest = root / "tmp" / "audio" / "burden-of-proof-raw.wav"
    print("composing Burden of Proof")
    audio = compose()
    write_wav(dest, audio)
    print(f"wrote {dest} duration={audio.shape[0] / SR:.3f}s peak={np.max(np.abs(audio)):.4f}")


if __name__ == "__main__":
    main()
