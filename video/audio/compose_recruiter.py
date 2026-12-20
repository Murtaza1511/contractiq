"""Original recruiter-cut music bed: Independent Check.

Punchy percussion, staccato strings, a confident bassline, and short
brass accents. Additive synthesis only. No third-party samples, no
covers, no stock libraries.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
DURATION = 110.0
BPM = 122.0
BEAT = 60.0 / BPM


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


def kick(length: float = 0.22) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = 148.0 * np.exp(-22.0 * t) + 42.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-7.5 * t)
    click = 0.22 * np.sin(2 * np.pi * 1800.0 * t) * np.exp(-70.0 * t)
    return 0.95 * (body + click) * envelope(n, 0.002, 0.06)


def snare(length: float = 0.16, rng: np.random.Generator | None = None) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    gen = rng or np.random.default_rng(7)
    noise = gen.normal(0.0, 1.0, n)
    # one-pole highpass-ish
    hp = np.zeros(n)
    hp[0] = noise[0]
    for i in range(1, n):
        hp[i] = 0.65 * (hp[i - 1] + noise[i] - noise[i - 1])
    body = 0.45 * np.sin(2 * np.pi * 190.0 * t) * np.exp(-18.0 * t)
    return 0.42 * (0.85 * hp * np.exp(-16.0 * t) + body) * envelope(n, 0.002, 0.05)


def hat(length: float = 0.055, vel: float = 0.22, rng: np.random.Generator | None = None) -> np.ndarray:
    n = int(length * SR)
    gen = rng or np.random.default_rng(11)
    noise = gen.normal(0.0, 1.0, n)
    hp = np.zeros(n)
    for i in range(1, n):
        hp[i] = 0.35 * (hp[i - 1] + noise[i] - noise[i - 1])
    t = np.arange(n) / SR
    return vel * hp * np.exp(-48.0 * t) * envelope(n, 0.001, 0.02)


def bass(note: float, length: float = 0.28, velocity: float = 0.72) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = (
        np.sin(2 * np.pi * freq * t)
        + 0.38 * np.sin(2 * np.pi * freq * 2.0 * t)
        + 0.12 * np.sin(2 * np.pi * freq * 3.0 * t)
    )
    click = 0.16 * np.sin(2 * np.pi * 70.0 * t) * np.exp(-36.0 * t)
    return velocity * (tone * np.exp(-6.2 * t) + click) * envelope(n, 0.004, 0.07)


def staccato(note: float, length: float = 0.11, velocity: float = 0.28) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = (
        np.sin(2 * np.pi * freq * t)
        + 0.42 * np.sin(2 * np.pi * freq * 2.01 * t)
        + 0.16 * np.sin(2 * np.pi * freq * 3.03 * t)
    )
    return velocity * tone * np.exp(-16.0 * t) * envelope(n, 0.003, 0.035)


def brass(note: float, length: float = 0.38, velocity: float = 0.34) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    tone = np.sin(2 * np.pi * freq * t)
    for harmonic, amp, decay in ((2, 0.62, 5.5), (3, 0.34, 7.5), (4, 0.18, 9.0), (6, 0.08, 12.0)):
        tone += amp * np.sin(2 * np.pi * freq * harmonic * 1.002 * t) * np.exp(-decay * t)
    rasp = 0.04 * np.sin(2 * np.pi * freq * 1.97 * t) * np.exp(-10.0 * t)
    return velocity * (tone + rasp) * envelope(n, 0.018, 0.10)


def pad_tone(length: float, freqs: tuple[float, ...], amp: float = 0.045) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    tone = np.zeros(n, dtype=np.float64)
    for i, freq in enumerate(freqs):
        detune = 1.0 + (0.0012 if i % 2 == 0 else -0.0012)
        tone += np.sin(2 * np.pi * freq * detune * t)
    lfo = 0.88 + 0.12 * np.sin(2 * np.pi * 0.11 * t)
    return amp * (tone / max(1, len(freqs))) * lfo * envelope(n, 1.6, 3.2)


def stereoize(mono: np.ndarray) -> np.ndarray:
    delay = int(0.011 * SR)
    right = np.zeros_like(mono)
    right[delay:] = mono[:-delay]
    left = 0.94 * mono + 0.06 * right
    right = 0.90 * right + 0.10 * mono
    return np.stack([left, right], axis=1)


def reverb(stereo: np.ndarray) -> np.ndarray:
    out = stereo.copy()
    taps = ((0.029, 0.22), (0.047, 0.14), (0.071, 0.09), (0.103, 0.06), (0.149, 0.04))
    for delay_s, gain in taps:
        d = int(delay_s * SR)
        if d < out.shape[0]:
            out[d:] += gain * stereo[:-d] * np.array([1.0, 0.9])
    return out


# Timeline anchors (seconds) matching assemble_recruiter.TIMELINE.
NOTICE_START = 52.0
NOTICE_END = 72.0
ARCH_START = 88.5
CLOSE_START = 104.5


def compose() -> np.ndarray:
    n = int(DURATION * SR)
    mix = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(20261220)
    kick_s = kick()
    snare_s = snare(rng=rng)
    hat_open = hat(0.07, 0.20, rng)
    hat_closed = hat(0.045, 0.14, rng)

    # Quiet harmonic glue. Duck during Notice Period.
    pad = pad_tone(DURATION, (midi_hz(45), midi_hz(52), midi_hz(57), midi_hz(64)), amp=0.038)
    duck = np.ones(n)
    duck[int(NOTICE_START * SR) : int(NOTICE_END * SR)] = 0.35
    mix += pad * duck

    # Opening brass sting and rising fifths.
    add(mix, brass(57, 0.55, 0.42), 0.12)
    add(mix, brass(64, 0.50, 0.34), 0.28)
    add(mix, brass(69, 0.70, 0.30), 0.48)
    add(mix, brass(76, 0.90, 0.22), 0.72)
    for i, note in enumerate((81, 76, 73, 69, 64, 69)):
        add(mix, staccato(note, 0.13, 0.30 - 0.02 * i), 1.10 + i * 0.10)

    beat = 0.0
    bar = 0
    while beat < DURATION - 0.2:
        in_notice = NOTICE_START <= beat < NOTICE_END
        in_open = beat < 6.5
        in_arch = beat >= ARCH_START
        in_close = beat >= CLOSE_START
        pos = bar % 4

        kick_gain = 0.0 if in_notice else (0.55 if in_open and beat < 2.0 else 1.0)
        if in_close:
            kick_gain *= 0.85
        if pos in (0, 2) and kick_gain:
            add(mix, kick_s, beat, gain=kick_gain)
            if in_arch and pos == 0:
                add(mix, kick_s, beat + BEAT * 0.5, gain=0.35)

        snare_gain = 0.0 if in_notice or beat < 3.2 else (1.15 if in_arch else 1.0)
        if pos in (1, 3) and snare_gain:
            add(mix, snare_s, beat, gain=snare_gain)

        hat_gain = 0.45 if in_notice else (0.7 if in_open else 1.0)
        add(mix, hat_closed if pos % 2 == 0 else hat_open, beat, gain=hat_gain)
        if not in_notice:
            add(mix, hat_closed, beat + BEAT * 0.5, gain=0.55 * hat_gain)
        if in_arch:
            add(mix, hat_closed, beat + BEAT * 0.25, gain=0.35)
            add(mix, hat_closed, beat + BEAT * 0.75, gain=0.30)

        # Bass: A2 ostinato with a walk on bars 3–4. Half notes in Notice.
        if in_notice:
            if pos == 0:
                add(mix, bass(45, 0.85, 0.32), beat)
            elif pos == 2:
                add(mix, bass(40, 0.85, 0.28), beat)
        elif not in_open or beat >= 2.4:
            roots = (45, 45, 40, 43) if (bar // 4) % 2 == 0 else (45, 47, 40, 45)
            note = roots[pos]
            add(mix, bass(note, 0.30 if in_arch else 0.26, 0.70 if in_arch else 0.62), beat)
            if in_arch and pos in (0, 2):
                add(mix, bass(note + 12, 0.14, 0.22), beat + BEAT * 0.5)

        # Staccato strings. 16ths in architecture, 8ths elsewhere, sparse in notice.
        if in_notice:
            if pos == 0:
                add(mix, staccato(69, 0.18, 0.12), beat)
                add(mix, staccato(73, 0.16, 0.10), beat + BEAT * 0.5)
            elif pos == 2:
                add(mix, staccato(76, 0.18, 0.11), beat)
        else:
            pattern_a = (69, 72, 76, 72)
            pattern_b = (71, 74, 76, 79)
            notes = pattern_a if (bar // 2) % 2 == 0 else pattern_b
            add(mix, staccato(notes[pos], 0.11, 0.22 if in_arch else 0.18), beat)
            add(mix, staccato(notes[pos] + 7, 0.09, 0.12 if in_arch else 0.09), beat + BEAT * 0.5)
            if in_arch:
                add(mix, staccato(notes[pos] + 12, 0.08, 0.08), beat + BEAT * 0.25)

        beat += BEAT
        bar += 1

    # Section brass accents (not a quoted theme — stacked fifths on downbeats).
    accents = [
        (6.5, (57, 64, 69)),
        (11.0, (52, 59, 64)),
        (19.5, (57, 64, 69)),
        (27.5, (52, 60, 67)),
        (36.0, (57, 64, 72)),
        (72.0, (55, 62, 67)),
        (80.5, (57, 64, 69)),
        (88.5, (52, 59, 64, 71)),
        (96.5, (57, 64, 69, 76)),
        (104.5, (57, 64, 69, 81)),
        (107.2, (52, 59, 64)),
        (108.6, (45, 57, 64, 69)),
    ]
    for start, chord in accents:
        for i, note in enumerate(chord):
            add(mix, brass(note, 0.42, 0.22 - 0.03 * i), start + i * 0.035)

    # Closing resolution: held tonic, no new motif.
    add(mix, brass(69, 2.4, 0.20), 107.8)
    add(mix, brass(64, 2.6, 0.16), 107.9)
    add(mix, brass(57, 2.8, 0.18), 108.0)
    add(mix, bass(33, 2.2, 0.40), 108.1)

    stereo = reverb(stereoize(mix))
    fade = np.ones(n)
    fade[: int(0.7 * SR)] = np.linspace(0.0, 1.0, int(0.7 * SR))
    fade[int(106.8 * SR) :] = np.linspace(1.0, 0.0, n - int(106.8 * SR))
    stereo *= fade[:, None]
    peak = np.max(np.abs(stereo)) or 1.0
    stereo = 0.52 * stereo / peak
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
    dest = root / "tmp" / "audio" / "independent-check-raw.wav"
    print("composing Independent Check")
    audio = compose()
    write_wav(dest, audio)
    print(f"wrote {dest} duration={audio.shape[0] / SR:.3f}s peak={np.max(np.abs(audio)):.4f}")


if __name__ == "__main__":
    main()
