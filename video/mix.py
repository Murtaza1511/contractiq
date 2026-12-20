"""Normalize the original music bed and mux it onto the silent master."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
SILENT = VIDEO_ROOT / "output" / "contractiq-silent-master.mp4"
FINAL = VIDEO_ROOT / "output" / "contractiq-final-master.mp4"
REPORT = VIDEO_ROOT / "output" / "final_master_report.md"
RAW = VIDEO_ROOT / "tmp" / "audio" / "evidence-line-raw.wav"
NORMALIZED = VIDEO_ROOT / "output" / "audio" / "evidence-line-160s.wav"
LICENSE_SRC = VIDEO_ROOT / "audio" / "LICENSE.md"
LICENSE_OUT = VIDEO_ROOT / "output" / "audio" / "LICENSE.md"

TARGET_I = -21.0
TARGET_TP = -1.5
TARGET_LRA = 11.0


class MixError(RuntimeError):
    """The final master could not be mixed."""


def run(command: list[str], *, label: str) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "command failed").strip().splitlines()
        raise MixError(f"{label}: {detail[-1] if detail else 'command failed'}")
    return completed


def loudnorm_measure(path: Path) -> dict:
    completed = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
            "-af",
            f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    text = completed.stderr or ""
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        raise MixError("loudnorm did not print measurement JSON")
    return json.loads(match.group(0))


def ebur128(path: Path) -> str:
    completed = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-filter_complex",
            "ebur128=peak=true",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    lines = [line for line in (completed.stderr or "").splitlines() if "I:" in line or "Peak:" in line or "LRA:" in line]
    return "\n".join(lines[-12:])


def normalize(raw: Path, dest: Path, measured: dict) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    filt = (
        "loudnorm="
        f"I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:"
        "linear=true:print_format=summary,"
        "afade=t=in:st=0:d=2.0,"
        "afade=t=out:st=155.5:d=4.5,"
        "alimiter=limit=0.89:level=false"
    )
    run(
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
        label="loudnorm",
    )


def mux(video: Path, audio: Path, dest: Path) -> None:
    run(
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
            "160",
            str(dest),
        ],
        label="mux",
    )


def probe(path: Path) -> dict:
    completed = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,nb_streams:stream=index,codec_type,codec_name,width,height,avg_frame_rate,pix_fmt,nb_frames,profile,bit_rate,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ],
        label=f"probe {path.name}",
    )
    return json.loads(completed.stdout)


def waveform(path: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(path),
            "-filter_complex",
            "aformat=channel_layouts=mono,compand,showwavespic=s=1920x240:colors=0x1f4f48",
            "-frames:v",
            "1",
            str(dest),
        ],
        label="waveform",
    )


def write_report(*, measured: dict, final_ebu: str, info: dict) -> None:
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    duration = float(info["format"]["duration"])
    lines = [
        "# S10.5 final master report",
        "",
        f"- Picture: `video/output/contractiq-silent-master.mp4` (copied, not re-encoded)",
        f"- Final: `{FINAL}`",
        f"- Duration: {duration:.3f}s",
        f"- Video: {video.get('width')}×{video.get('height')} {video.get('avg_frame_rate')} {video.get('codec_name')} {video.get('pix_fmt')}",
        f"- Audio: {audio.get('codec_name')} {audio.get('sample_rate')} Hz {audio.get('channels')}ch",
        "",
        "## Music",
        "",
        "- Title: *Evidence Line*",
        "- Source: original synthesis in `video/audio/compose.py`",
        "- License record: `video/audio/LICENSE.md`",
        "- Bed: `video/output/audio/evidence-line-160s.wav`",
        "- No third-party samples, no paid music API, no narration",
        "",
        "## Loudness",
        "",
        f"- Target: {TARGET_I:.1f} LUFS integrated, true peak {TARGET_TP:.1f} dBTP",
        f"- Input integrated: {measured.get('input_i')} LUFS",
        f"- Input true peak: {measured.get('input_tp')} dBTP",
        f"- Input LRA: {measured.get('input_lra')}",
        "",
        "Muxed-master ebur128 summary is written after measurement. Generator log:",
        "",
        "```",
        final_ebu[-800:] if len(final_ebu) > 800 else final_ebu,
        "```",
        "",
        "## Mix notes",
        "",
        "- Opening fades in over 2 seconds.",
        "- Notice Period (01:25–01:53) is thinner and quieter. Pulse is removed there so the quote remains the focus.",
        "- Closing fade begins at 02:35.5 and reaches silence with the last frame.",
        "- Video bitstream was copied from the silent master.",
        "",
        "## Listening limitation",
        "",
        "This environment cannot perform a true headphone listen. Validation is from loudness meters, waveform inspection, stream metadata, and duration checks.",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if not SILENT.is_file():
        raise MixError("silent master is missing")
    if shutil.disk_usage(VIDEO_ROOT).free < 200 * 1024 * 1024:
        raise MixError("less than 200 MiB of disk space is free")
    compose = VIDEO_ROOT / "audio" / "compose.py"
    run([sys.executable, str(compose)], label="compose")
    measured = loudnorm_measure(RAW)
    print("measured", {k: measured.get(k) for k in ("input_i", "input_tp", "input_lra")})
    normalize(RAW, NORMALIZED, measured)
    mux(SILENT, NORMALIZED, FINAL)
    shutil.copy2(LICENSE_SRC, LICENSE_OUT)
    info = probe(FINAL)
    waveform(NORMALIZED, VIDEO_ROOT / "output" / "audio" / "evidence-line-waveform.png")
    write_report(measured=measured, final_ebu=ebur128(FINAL), info=info)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio_streams = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if abs(duration - 160) > 0.05:
        raise MixError(f"duration is {duration:.3f}s, not 160s")
    if video.get("width") != 1920 or video.get("height") != 1080:
        raise MixError("final master is not 1920x1080")
    if not audio_streams:
        raise MixError("final master has no audio stream")
    print("final master", FINAL)
    print(f"duration {duration:.3f}s audio={audio_streams[0].get('codec_name')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MixError as exc:
        print(f"S10.5 mix failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
