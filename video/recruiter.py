"""S13 recruiter cut: assemble, mix, and technical QA."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

import assemble_recruiter
import mix_recruiter
from PIL import Image

FINAL = VIDEO_ROOT / "output" / "contractiq-recruiter-master.mp4"
QA_REPORT = VIDEO_ROOT / "output" / "recruiter_qa_report.md"
CONTACT = VIDEO_ROOT / "output" / "recruiter_contact_sheet.png"
FRAMES = VIDEO_ROOT / "tmp" / "recruiter" / "qa"
TARGET = 110.0


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout or "failed")[-800:])
    return completed


def probe(path: Path) -> dict:
    completed = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "format=duration,size:stream=index,codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,pix_fmt,nb_read_frames,profile,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ]
    )
    return json.loads(completed.stdout)


def extract(path: Path, dest: Path, when: float) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(path),
            "-ss",
            f"{when:.3f}",
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(dest),
        ]
    )
    return dest


def accent_through_c(image_path: Path, y0: int, y1: int) -> int:
    """Count accent-green pixels in the C stem, excluding the CQ mark above."""
    image = Image.open(image_path).convert("RGB")
    hits = 0
    for y in range(y0, y1):
        for x in range(155, 215):
            r, g, b = image.getpixel((x, y))
            if abs(r - 31) < 12 and abs(g - 79) < 18 and abs(b - 72) < 18:
                hits += 1
    return hits


def ebur128(path: Path) -> tuple[str, float | None, float | None]:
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
    text = completed.stderr or ""
    integrated = None
    true_peak = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("I:") and "LUFS" in stripped:
            try:
                integrated = float(stripped.split()[1])
            except (IndexError, ValueError):
                pass
        if "Peak:" in stripped and "dBFS" in stripped:
            try:
                true_peak = float(stripped.split()[-2])
            except (IndexError, ValueError):
                pass
    return text, integrated, true_peak


def qa() -> list[str]:
    FRAMES.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    info = probe(FINAL)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    if abs(duration - TARGET) > 0.08:
        failures.append(f"duration {duration:.3f}s not {TARGET}")
    if duration < 105 or duration > 120:
        failures.append(f"duration {duration:.3f}s outside 105–120s")
    if video.get("width") != 1920 or video.get("height") != 1080:
        failures.append("not 1920x1080")
    if video.get("avg_frame_rate") not in ("30/1", "30"):
        failures.append(f"frame rate {video.get('avg_frame_rate')}")
    if video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p":
        failures.append("video codec/pix_fmt")
    if str(video.get("profile", "")).lower() not in ("high", "100"):
        failures.append(f"profile {video.get('profile')}")
    if audio.get("codec_name") != "aac" or audio.get("channels") != 2:
        failures.append("audio codec/channels")
    if str(audio.get("sample_rate")) != "48000":
        failures.append("sample rate")

    decode = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(FINAL), "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    if decode.returncode != 0 or (decode.stderr or "").strip():
        failures.append("decode errors")

    black = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(FINAL),
            "-vf",
            "blackdetect=d=0.4:pic_th=0.98",
            "-an",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    black_lines = [line for line in (black.stderr or "").splitlines() if "black_start" in line]
    # Opening fade-in may flag sub-0.3s black. Anything longer is a gap.
    long_black = []
    for line in black_lines:
        if "black_duration:" in line:
            try:
                value = float(line.split("black_duration:")[-1].split()[0])
            except ValueError:
                value = 1.0
            if value >= 0.4:
                long_black.append(line.strip())
    if long_black:
        failures.append("unexpected black gap")

    stamps = {
        "opening": 1.2,
        "problem": 8.2,
        "workspace": 14.0,
        "upload": 23.0,
        "extraction": 30.5,
        "results": 40.0,
        "notice": 62.0,
        "license": 76.0,
        "run": 84.0,
        "architecture": 96.0,
        "closing": 107.5,
    }
    paths = {name: extract(FINAL, FRAMES / f"{name}.png", when) for name, when in stamps.items()}
    opening_hits = accent_through_c(paths["opening"], 450, 530)
    closing_hits = accent_through_c(paths["closing"], 466, 546)
    if opening_hits:
        failures.append(f"opening C still has {opening_hits} accent pixels")
    if closing_hits:
        failures.append(f"closing C still has {closing_hits} accent pixels")

    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(FINAL),
            "-vf",
            "fps=0.5,scale=192:108,tile=10x6",
            "-frames:v",
            "1",
            str(CONTACT),
        ]
    )

    ebu_text, integrated, true_peak = ebur128(FINAL)
    if integrated is None or not (-19.0 <= integrated <= -15.0):
        failures.append(f"integrated loudness {integrated}")
    if true_peak is None or true_peak > -1.0:
        failures.append(f"true peak {true_peak}")

    lines = [
        "# S13 recruiter master QA",
        "",
        f"- Asset: `{FINAL}`",
        "- Older 160s masters are not required.",
        f"- Contact sheet: `{CONTACT}`",
        "",
        "## Technical",
        "",
        f"- Duration: {duration:.3f}s (target {TARGET:.1f}s, window 105–120)",
        f"- Video: {video.get('width')}×{video.get('height')} {video.get('avg_frame_rate')} {video.get('codec_name')} {video.get('profile')} {video.get('pix_fmt')}",
        f"- Audio: {audio.get('codec_name')} {audio.get('sample_rate')} Hz {audio.get('channels')}ch",
        f"- Size: {info['format'].get('size')} bytes",
        f"- Decode: {'clean' if decode.returncode == 0 and not (decode.stderr or '').strip() else 'ERRORS'}",
        f"- Long black gaps (>=0.4s): {len(long_black)}",
        "",
        "## Logo",
        "",
        f"- Opening C accent pixels in letter (y=450–530): {opening_hits}",
        f"- Closing C accent pixels in letter (y=466–546): {closing_hits}",
        "- Root cause of the original defect: a 4 px `#1f4f48` rectangle at (160,470)–(208,474) sat inside the Iowan 92 pt wordmark bbox (160,454)–(635,537) and cut the C. The bar was removed. The CQ mark sits above the type.",
        "",
        "## Loudness",
        "",
        f"- Integrated: {integrated} LUFS (target −16 to −18)",
        f"- True peak: {true_peak} dBTP (limit −1.0)",
        "",
        "```",
        "\n".join(
            [
                line
                for line in ebu_text.splitlines()
                if "I:" in line or "LRA:" in line or "Peak:" in line or "Summary" in line
            ][-12:]
        ),
        "```",
        "",
        "## Story stamps",
        "",
        "| Time | File | Expected |",
        "| --- | --- | --- |",
        "| 00:01.2 | opening.png | ContractIQ wordmark, no line through C |",
        "| 00:08.2 | problem.png | Model answer is not automatically trustworthy |",
        "| 00:14 | workspace.png | Empty local workspace |",
        "| 00:23 | upload.png | Sample agreement action |",
        "| 00:30.5 | extraction.png | Extracting terms or results |",
        "| 00:40 | results.png | 13-field review |",
        "| 01:02 | notice.png | Quote found, value not in quote |",
        "| 01:16 | license.png | License Grant not found |",
        "| 01:24 | run.png | Offline demo run details |",
        "| 01:36 | architecture.png | Serving path |",
        "| 01:47.5 | closing.png | Clean closing wordmark |",
        "",
        "## Listening limitation",
        "",
        "No headphone listen was performed in this environment. Musical taste, mix balance, and whether the Notice Period reduction feels right require a human listen.",
        "",
        "## Verdict",
        "",
        ("FAIL: " + "; ".join(failures)) if failures else "PASS on technical checks. Subjective listen still required.",
    ]
    QA_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if failures:
        raise RuntimeError("QA failed: " + "; ".join(failures))
    print("qa pass", FINAL, f"{duration:.3f}s", f"I={integrated}", f"TP={true_peak}")
    return failures


def main() -> int:
    assemble_recruiter.main()
    mix_recruiter.main()
    qa()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"S13 recruiter pipeline failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
