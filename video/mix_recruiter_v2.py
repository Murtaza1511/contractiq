"""Normalize Burden of Proof and mux it onto the recruiter v2 silent master."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

import mix as mx

SILENT = VIDEO_ROOT / "output" / "contractiq-recruiter-silent-v2.mp4"
FINAL = VIDEO_ROOT / "output" / "contractiq-recruiter-master-v2.mp4"
REBUILD = VIDEO_ROOT / "output" / "contractiq-recruiter-master-v2-rebuild.mp4"
REPORT = VIDEO_ROOT / "output" / "recruiter_v2_mix_report.md"
RAW = VIDEO_ROOT / "tmp" / "audio" / "burden-of-proof-raw.wav"
NORMALIZED = VIDEO_ROOT / "output" / "audio" / "burden-of-proof-102s.wav"
WAVEFORM = VIDEO_ROOT / "output" / "audio" / "burden-of-proof-waveform.png"
TARGET_DURATION = 102.0
TARGET_I = -16.8
TARGET_TP = -5.0
TARGET_LRA = 9.0
APPROVED_MD5 = "52284e7d2527f59291ae8412ed76af7a"


def file_md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mix_destination() -> Path:
    """Keep the approved v2 master when it is still on disk with the published hash."""
    if FINAL.is_file() and file_md5(FINAL) == APPROVED_MD5:
        return REBUILD
    return FINAL


def mux(video: Path, audio: Path, dest: Path, duration: float) -> None:
    mx.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video),
            "-i",
            str(audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            "-t",
            f"{duration:.4f}",
            str(dest),
        ],
        label="recruiter v2 mux",
    )


def normalize(raw: Path, dest: Path, measured: dict) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = TARGET_DURATION - 3.0
    filt = (
        "loudnorm="
        f"I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:"
        "linear=true:print_format=summary,"
        "afade=t=in:st=0:d=0.55,"
        f"afade=t=out:st={fade_out_start:.3f}:d=2.9,"
        "volume=2.0dB"
    )
    mx.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(raw),
            "-af",
            filt,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s24le",
            str(dest),
        ],
        label="recruiter v2 loudnorm",
    )


def write_report(*, dest: Path, measured: dict, final_ebu: str, info: dict) -> None:
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    duration = float(info["format"]["duration"])
    preserved = FINAL.is_file() and dest != FINAL
    lines = [
        "# S13.2 recruiter v2 mix report",
        "",
        f"- Picture: `{SILENT}` (copied, not re-encoded)",
        f"- Mix output: `{dest}`",
        f"- Duration: {duration:.3f}s",
        (
            f"- Approved v2 preserved at `{FINAL}` md5 `{APPROVED_MD5}`"
            if preserved
            else f"- Canonical master: `{FINAL}`"
        ),
        "- Older 160s and recruiter v1 masters are not required.",
        f"- Video: {video.get('width')}×{video.get('height')} {video.get('avg_frame_rate')} {video.get('codec_name')} {video.get('pix_fmt')}",
        f"- Audio: {audio.get('codec_name')} {audio.get('sample_rate')} Hz {audio.get('channels')}ch",
        "",
        "## Music",
        "",
        "- Title: *Burden of Proof*",
        "- Source: original synthesis in `video/audio/compose_recruiter_v2.py`",
        "- License record: `video/audio/LICENSE.md`",
        f"- Bed: `{NORMALIZED}`",
        "- Key center: D (v1 Independent Check was A). Tempo: 128 BPM (v1 was 122).",
        "- Opening: stacked D fifths plus an immediate kick. Closing: D major lift.",
        "- No third-party samples, no paid music API, no narration, no cover.",
        "- Not a volume or speed change of Independent Check.",
        "",
        "## Loudness",
        "",
        f"- Target: {TARGET_I:.1f} LUFS integrated, true peak {TARGET_TP:.1f} dBTP",
        f"- Input integrated: {measured.get('input_i')} LUFS",
        f"- Input true peak: {measured.get('input_tp')} dBTP",
        f"- Input LRA: {measured.get('input_lra')}",
        "",
        "```",
        final_ebu[-800:] if len(final_ebu) > 800 else final_ebu,
        "```",
        "",
        "## Mix notes",
        "",
        "- Opening fades in over 0.55 seconds.",
        "- Notice Period (00:48.5–01:07) drops kick and snare. Hats and thin strings remain.",
        "- Architecture (01:22) restores full rhythm plus extra string subdivisions.",
        "- Closing cadence from 01:36.5.",
        "",
        "## Listening limitation",
        "",
        "This environment cannot perform a true headphone listen. Validation is from loudness meters, waveform inspection, stream metadata, and duration checks.",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> Path:
    if not SILENT.is_file():
        raise mx.MixError("recruiter v2 silent master is missing")
    dest = mix_destination()
    compose = VIDEO_ROOT / "audio" / "compose_recruiter_v2.py"
    mx.TARGET_I = TARGET_I
    mx.TARGET_TP = TARGET_TP
    mx.TARGET_LRA = TARGET_LRA
    mx.run([sys.executable, str(compose)], label="compose recruiter v2")
    measured = mx.loudnorm_measure(RAW)
    print("measured", {k: measured.get(k) for k in ("input_i", "input_tp", "input_lra")})
    normalize(RAW, NORMALIZED, measured)
    mux(SILENT, NORMALIZED, dest, TARGET_DURATION)
    info = mx.probe(dest)
    mx.waveform(NORMALIZED, WAVEFORM)
    write_report(dest=dest, measured=measured, final_ebu=mx.ebur128(dest), info=info)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if abs(duration - TARGET_DURATION) > 0.08:
        raise mx.MixError(f"duration is {duration:.3f}s, not {TARGET_DURATION}s")
    if video.get("width") != 1920 or video.get("height") != 1080:
        raise mx.MixError("final master is not 1920x1080")
    if not audio_streams:
        raise mx.MixError("final master has no audio stream")
    if dest != FINAL:
        print("approved v2 preserved", FINAL)
    print("recruiter master v2", dest)
    print(f"duration {duration:.3f}s audio={audio_streams[0].get('codec_name')}")
    return dest


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except mx.MixError as exc:
        print(f"S13.2 mix failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
