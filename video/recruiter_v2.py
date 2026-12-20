"""S13.2 recruiter cut: assemble, mix, and technical QA.

Rebuilds from preserved scene captures and original music. If the approved v2
master is on disk with the published hash, mix writes a rebuild file instead
of overwriting it.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

import assemble_recruiter_v2
import mix_recruiter_v2
from PIL import Image

FINAL = VIDEO_ROOT / "output" / "contractiq-recruiter-master-v2.mp4"
QA_REPORT = VIDEO_ROOT / "output" / "recruiter_v2_qa_report.md"
CONTACT = VIDEO_ROOT / "output" / "recruiter_v2_contact_sheet.png"
FRAMES = VIDEO_ROOT / "tmp" / "recruiter_v2" / "qa"
APPROVED_V2_MD5 = "52284e7d2527f59291ae8412ed76af7a"
TARGET = 102.0


def md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


def qa(asset: Path | None = None) -> list[str]:
    FRAMES.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    target = asset or FINAL
    approved_hash = None
    if FINAL.is_file() and target != FINAL:
        approved_hash = md5(FINAL)
        if approved_hash != APPROVED_V2_MD5:
            failures.append("approved v2 master hash changed")

    info = probe(target)
    duration = float(info["format"]["duration"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = next(s for s in info["streams"] if s["codec_type"] == "audio")
    if abs(duration - TARGET) > 0.08:
        failures.append(f"duration {duration:.3f}s not {TARGET}")
    if duration < 95 or duration > 110:
        failures.append(f"duration {duration:.3f}s outside 95–110s")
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
        ["ffmpeg", "-v", "error", "-i", str(target), "-f", "null", "-"],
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
            str(target),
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
        "opening": 1.1,
        "problem": 7.6,
        "workspace": 13.5,
        "upload": 22.5,
        "extraction": 29.5,
        "results": 38.0,
        "notice": 56.0,
        "license": 70.0,
        "run": 78.0,
        "architecture": 88.0,
        "closing": 99.5,
    }
    paths = {name: extract(target, FRAMES / f"{name}.png", when) for name, when in stamps.items()}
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
            str(target),
            "-vf",
            "fps=0.5,scale=192:108,tile=10x6",
            "-frames:v",
            "1",
            str(CONTACT),
        ]
    )

    ebu_text, integrated, true_peak = ebur128(target)
    if integrated is None or not (-18.5 <= integrated <= -15.5):
        failures.append(f"integrated loudness {integrated}")
    if true_peak is None or true_peak > -1.0:
        failures.append(f"true peak {true_peak}")

    lines = [
        "# S13.2 recruiter master v2 QA",
        "",
        f"- Asset: `{target}`",
        (
            f"- Approved v2: `{FINAL}` md5 `{approved_hash}`"
            if approved_hash is not None
            else f"- Approved v2: not on disk (canonical write is `{FINAL}`)"
        ),
        "- Older 160s and recruiter v1 masters are not required.",
        f"- Contact sheet: `{CONTACT}`",
        "",
        "## Technical",
        "",
        f"- Duration: {duration:.3f}s (target {TARGET:.1f}s, window 95–110)",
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
        "| 00:01.1 | opening.png | ContractIQ wordmark, no line through C |",
        "| 00:07.6 | problem.png | Extraction is easy. Trust is the hard part. |",
        "| 00:13.5 | workspace.png | Empty workspace, arrow pointer |",
        "| 00:22.5 | upload.png | Sample agreement, arrow pointer |",
        "| 00:29.5 | extraction.png | Extracting terms or results |",
        "| 00:38 | results.png | 13-field review |",
        "| 00:56 | notice.png | Quote found, value not in quote |",
        "| 01:10 | license.png | License Grant not found |",
        "| 01:18 | run.png | Offline demonstration |",
        "| 01:28 | architecture.png | Serving path |",
        "| 01:39.5 | closing.png | Clean closing wordmark |",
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
    print("qa pass", target, f"{duration:.3f}s", f"I={integrated}", f"TP={true_peak}")
    return failures


def main() -> int:
    assemble_recruiter_v2.main()
    dest = mix_recruiter_v2.main()
    qa(dest)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"S13.2 recruiter pipeline failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
