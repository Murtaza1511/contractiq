"""Compose the original 160-second ContractIQ music bed.

The cue is original synthesis: additive piano, Karplus-Strong plucked
strings, a slow pad, and a quiet pulse. No third-party samples.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
DURATION = 160.0
BPM = 86.0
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


def piano(note: float, length: float, velocity: float = 0.7) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    freq = midi_hz(note)
    partials = (
        (1.00, 1.000, 2.8),
        (0.42, 2.003, 3.4),
        (0.18, 3.010, 4.2),
        (0.08, 4.021, 5.1),
        (0.04, 5.037, 6.0),
    )
    tone = np.zeros(n, dtype=np.float64)
    for amp, ratio, decay in partials:
        tone += amp * np.sin(2 * np.pi * freq * ratio * t) * np.exp(-decay * t)
    hammer = 0.08 * np.sin(2 * np.pi * freq * 0.5 * t) * np.exp(-18.0 * t)
    noise = 0.03 * np.random.normal(0.0, 1.0, n) * np.exp(-40.0 * t)
    return velocity * (tone + hammer + noise) * envelope(n, 0.008, min(0.6, length * 0.35))


def pluck(note: float, length: float, velocity: float = 0.45) -> np.ndarray:
    freq = midi_hz(note)
    period = max(2, int(SR / freq))
    buf = np.random.uniform(-1.0, 1.0, period)
    n = int(length * SR)
    out = np.zeros(n, dtype=np.float64)
    idx = 0
    decay = 0.988 if note < 62 else 0.984
    for i in range(n):
        out[i] = buf[idx]
        nxt = (idx + 1) % period
        buf[idx] = 0.5 * (buf[idx] + buf[nxt]) * decay
        idx = nxt
    return velocity * out * envelope(n, 0.004, min(0.5, length * 0.4))


def pad_tone(length: float, freqs: tuple[float, ...], amp: float = 0.08) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    tone = np.zeros(n, dtype=np.float64)
    for i, freq in enumerate(freqs):
        detune = 1.0 + (0.0015 if i % 2 == 0 else -0.0015)
        tone += np.sin(2 * np.pi * freq * detune * t)
        tone += 0.35 * np.sin(2 * np.pi * freq * 2.0 * t)
    lfo = 0.85 + 0.15 * np.sin(2 * np.pi * 0.07 * t)
    return amp * (tone / max(1, len(freqs))) * lfo * envelope(n, 2.4, 4.0)


def pulse_tick(length: float) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    click = np.sin(2 * np.pi * 180.0 * t) * np.exp(-28.0 * t)
    body = 0.35 * np.sin(2 * np.pi * 90.0 * t) * np.exp(-14.0 * t)
    return 0.07 * (click + body) * envelope(n, 0.002, min(0.12, length))


def add(mix: np.ndarray, sound: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * SR)
    if start >= mix.shape[0]:
        return
    end = min(mix.shape[0], start + sound.shape[0])
    mix[start:end] += gain * sound[: end - start]


def stereoize(mono: np.ndarray) -> np.ndarray:
    delay = int(0.012 * SR)
    right = np.zeros_like(mono)
    right[delay:] = mono[:-delay]
    left = 0.96 * mono + 0.04 * right
    right = 0.92 * right + 0.08 * mono
    return np.stack([left, right], axis=1)


def reverb(stereo: np.ndarray) -> np.ndarray:
    out = stereo.copy()
    taps = ((0.037, 0.28), (0.061, 0.18), (0.089, 0.12), (0.127, 0.08), (0.181, 0.05))
    for delay_s, gain in taps:
        d = int(delay_s * SR)
        if d < out.shape[0]:
            out[d:] += gain * stereo[:-d] * np.array([1.0, 0.92])
    return out


def place_chord(mix: np.ndarray, notes: tuple[int, ...], start: float, length: float, kind: str) -> None:
    for i, note in enumerate(notes):
        stagger = start + i * 0.045
        vel = 0.62 - 0.05 * i
        if kind == "piano":
            add(mix, piano(note, length, vel), stagger)
        else:
            add(mix, pluck(note, length * 0.85, vel * 0.7), stagger)


def compose() -> np.ndarray:
    n = int(DURATION * SR)
    mix = np.zeros(n, dtype=np.float64)
    rng = np.random.default_rng(20261220)

    # Opening pad through the close, with a quieter Notice Period.
    mix += pad_tone(DURATION, (midi_hz(50), midi_hz(57), midi_hz(62)), amp=0.055)

    # Piano landmarks
    piano_events = [
        (0.8, 62, 3.2, 0.55),
        (4.2, 66, 2.8, 0.48),
        (7.6, 69, 3.4, 0.42),
        (12.4, 50, 2.6, 0.58),
        (14.8, 57, 2.4, 0.5),
        (17.6, 62, 3.0, 0.46),
        (22.0, 66, 2.2, 0.4),
        (29.6, 55, 2.4, 0.5),
        (32.2, 59, 2.2, 0.46),
        (35.0, 62, 2.8, 0.44),
        (38.4, 57, 2.0, 0.42),
        (40.6, 61, 2.4, 0.48),
        (44.8, 62, 2.2, 0.5),
        (48.4, 66, 2.0, 0.44),
        (52.0, 69, 2.6, 0.4),
        (56.4, 74, 2.2, 0.34),
        (61.0, 50, 2.8, 0.5),
        (64.6, 57, 2.2, 0.44),
        (68.0, 62, 2.4, 0.46),
        (72.4, 67, 2.2, 0.4),
        (76.8, 69, 2.6, 0.38),
        (81.2, 66, 2.4, 0.36),
        # Notice Period: thinner, higher, quieter
        (86.4, 74, 2.8, 0.22),
        (92.0, 69, 3.2, 0.2),
        (98.4, 73, 2.6, 0.18),
        (104.8, 74, 3.0, 0.2),
        (110.2, 69, 2.4, 0.18),
        (113.8, 55, 2.4, 0.4),
        (117.2, 59, 2.2, 0.36),
        (121.0, 62, 2.6, 0.38),
        (125.6, 57, 2.2, 0.42),
        (128.8, 61, 2.4, 0.4),
        (132.4, 64, 2.6, 0.36),
        (137.2, 62, 2.0, 0.46),
        (140.0, 64, 2.0, 0.42),
        (142.8, 66, 2.2, 0.4),
        (145.8, 69, 2.4, 0.38),
        (149.2, 74, 2.8, 0.34),
        (154.0, 62, 4.8, 0.5),
        (156.2, 66, 3.6, 0.36),
        (157.4, 69, 2.6, 0.28),
        (158.2, 74, 1.8, 0.2),
    ]
    for start, note, length, vel in piano_events:
        add(mix, piano(note, length, vel), start + float(rng.uniform(-0.02, 0.02)))

    # Muted guitar arpeggios, skipped through the Notice Period.
    arpeggios = [
        (13.0, (50, 57, 62, 66), 1.8),
        (18.5, (50, 57, 62, 69), 1.8),
        (24.0, (50, 54, 57, 62), 1.8),
        (30.2, (55, 59, 62, 67), 1.8),
        (36.6, (57, 61, 64, 69), 1.8),
        (45.6, (50, 57, 62, 66), 1.6),
        (51.0, (55, 62, 67, 71), 1.6),
        (57.2, (57, 64, 69, 74), 1.6),
        (63.4, (50, 57, 62, 66), 1.6),
        (69.8, (54, 57, 62, 69), 1.6),
        (76.0, (55, 59, 62, 67), 1.6),
        (114.4, (55, 59, 62, 67), 1.6),
        (120.6, (57, 61, 64, 69), 1.6),
        (126.8, (50, 57, 62, 66), 1.6),
        (133.2, (57, 61, 66, 69), 1.6),
        (138.4, (50, 57, 62, 66), 1.5),
        (144.0, (54, 57, 62, 69), 1.5),
        (149.6, (55, 62, 66, 74), 1.6),
        (154.8, (50, 57, 62, 69), 2.2),
    ]
    for start, notes, length in arpeggios:
        for i, note in enumerate(notes):
            add(mix, pluck(note, length, 0.28 - 0.03 * i), start + i * (BEAT * 0.48))

    # Light electronic pulse from extraction through results, then again after Notice.
    pulse_windows = [(44.0, 84.5), (113.2, 136.5)]
    for window_start, window_end in pulse_windows:
        t = window_start
        while t < window_end:
            add(mix, pulse_tick(0.22), t, gain=0.85)
            t += BEAT

    # Quiet air texture, reduced during Notice Period.
    air = rng.normal(0.0, 0.004, n)
    # one-pole lowpass
    for i in range(1, n):
        air[i] = 0.02 * air[i] + 0.98 * air[i - 1]
    duck = np.ones(n)
    notice = slice(int(85.0 * SR), int(113.0 * SR))
    duck[notice] = 0.45
    mix += air * duck * envelope(n, 3.0, 5.0)

    stereo = reverb(stereoize(mix))
    fade = np.ones(n)
    fade[: int(2.2 * SR)] = np.linspace(0.0, 1.0, int(2.2 * SR))
    fade[int(155.5 * SR) :] = np.linspace(1.0, 0.0, n - int(155.5 * SR))
    stereo *= fade[:, None]
    peak = np.max(np.abs(stereo)) or 1.0
    stereo = 0.45 * stereo / peak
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
    dest = root / "tmp" / "audio" / "evidence-line-raw.wav"
    print("composing original bed")
    audio = compose()
    write_wav(dest, audio)
    print(f"wrote {dest} duration={audio.shape[0] / SR:.3f}s peak={np.max(np.abs(audio)):.4f}")


if __name__ == "__main__":
    main()
