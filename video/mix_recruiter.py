"""Normalize Independent Check and mux it onto the recruiter silent master."""

from __future__ import annotations

import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

import mix as mx

SILENT = VIDEO_ROOT / "output" / "contractiq-recruiter-silent.mp4"
FINAL = VIDEO_ROOT / "output" / "contractiq-recruiter-master.mp4"
REPORT = VIDEO_ROOT / "output" / "recruiter_mix_report.md"
RAW = VIDEO_ROOT / "tmp" / "audio" / "independent-check-raw.wav"
NORMALIZED = VIDEO_ROOT / "output" / "audio" / "independent-check-110s.wav"
WAVEFORM = VIDEO_ROOT / "output" / "audio" / "independent-check-waveform.png"
TARGET_DURATION = 110.0
TARGET_I = -17.5
TARGET_TP = -1.8
TARGET_LRA = 9.0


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
        label="recruiter mux",
    )


def normalize(raw: Path, dest: Path, measured: dict) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fade_out_start = TARGET_DURATION - 3.4
    filt = (
        "loudnorm="
        f"I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:"
        "linear=true:print_format=summary,"
        "afade=t=in:st=0:d=0.7,"
        f"afade=t=out:st={fade_out_start:.3f}:d=3.3,"
        "alimiter=limit=0.75:level=false"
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
        label="recruiter loudnorm",
    )


def write_report(*, measured: dict, final_ebu: str, info: dict) -> None:
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    duration = float(info["format"]["duration"])
    lines = [
        "# S13 recruiter mix report",
        "",
        f"- Picture: `{SILENT}` (copied, not re-encoded)",
        f"- Final: `{FINAL}`",
        f"- Duration: {duration:.3f}s",
        "- Older 160s masters are not required.",
        f"- Video: {video.get('width')}×{video.get('height')} {video.get('avg_frame_rate')} {video.get('codec_name')} {video.get('pix_fmt')}",
        f"- Audio: {audio.get('codec_name')} {audio.get('sample_rate')} Hz {audio.get('channels')}ch",
        "",
        "## Music",
        "",
        "- Title: *Independent Check*",
        "- Source: original synthesis in `video/audio/compose_recruiter.py`",
        "- License record: `video/audio/LICENSE.md`",
        f"- Bed: `{NORMALIZED}`",
        "- No third-party samples, no paid music API, no narration, no cover",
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
        "- Opening fades in over 0.7 seconds.",
        "- Notice Period (00:52–01:12) drops kick and snare. Hats and thin strings remain.",
        "- Architecture (01:28.5) restores full rhythm plus extra string subdivisions.",
        "- Closing cadence from 01:44.5. Picture is copied from the recruiter silent master.",
        "",
        "## Listening limitation",
        "",
        "This environment cannot perform a true headphone listen. Validation is from loudness meters, waveform inspection, stream metadata, and duration checks.",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if not SILENT.is_file():
        raise mx.MixError("recruiter silent master is missing")
    compose = VIDEO_ROOT / "audio" / "compose_recruiter.py"
    mx.TARGET_I = TARGET_I
    mx.TARGET_TP = TARGET_TP
    mx.TARGET_LRA = TARGET_LRA
    mx.run([sys.executable, str(compose)], label="compose recruiter")
    measured = mx.loudnorm_measure(RAW)
    print("measured", {k: measured.get(k) for k in ("input_i", "input_tp", "input_lra")})
    normalize(RAW, NORMALIZED, measured)
    mux(SILENT, NORMALIZED, FINAL, TARGET_DURATION)
    info = mx.probe(FINAL)
    mx.waveform(NORMALIZED, WAVEFORM)
    write_report(measured=measured, final_ebu=mx.ebur128(FINAL), info=info)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if abs(duration - TARGET_DURATION) > 0.08:
        raise mx.MixError(f"duration is {duration:.3f}s, not {TARGET_DURATION}s")
    if video.get("width") != 1920 or video.get("height") != 1080:
        raise mx.MixError("final master is not 1920x1080")
    if not audio_streams:
        raise mx.MixError("final master has no audio stream")
    print("recruiter master", FINAL)
    print(f"duration {duration:.3f}s audio={audio_streams[0].get('codec_name')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except mx.MixError as exc:
        print(f"S13 mix failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
