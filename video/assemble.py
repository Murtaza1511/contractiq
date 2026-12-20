"""Assemble the S10.4 silent 2:40 master from captured scenes and motion cards."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
REPO_ROOT = VIDEO_ROOT.parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

from graphics.cards import (  # noqa: E402
    render_architecture_frame,
    render_closing,
    render_opening,
    render_overlay,
    ARCHITECTURE_STEPS,
)

SCENES_DIR = VIDEO_ROOT / "output" / "scenes"
OUTPUT_DIR = VIDEO_ROOT / "output"
TMP_DIR = VIDEO_ROOT / "tmp" / "assembly"
GRAPHICS_DIR = VIDEO_ROOT / "tmp" / "graphics"
MASTER_PATH = OUTPUT_DIR / "contractiq-silent-master.mp4"
REPORT_PATH = OUTPUT_DIR / "assembly_report.md"
CONTACT_PATH = OUTPUT_DIR / "silent_master_contact_sheet.png"

WIDTH, HEIGHT = 1920, 1080
FPS = 30
FADE_FRAMES = 10
FADE = FADE_FRAMES / FPS
UI_W, UI_H = 1440, 900
PAD_X, PAD_Y = (WIDTH - UI_W) // 2, (HEIGHT - UI_H) // 2
FRAME = "0x1b2826"
CRF = "16"
PRESET = "slow"

TIMELINE = (
    ("01_opening", 12.0),
    ("02_workspace", 17.0),
    ("03_upload", 15.0),
    ("04_extraction", 16.0),
    ("05_results", 25.0),
    ("06_notice", 28.0),
    ("07_license", 12.0),
    ("08_run_details", 12.0),
    ("09_architecture", 17.0),
    ("10_closing", 6.0),
)


class AssemblyError(RuntimeError):
    """The silent master could not be assembled."""


def run(command: list[str], *, label: str) -> None:
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "ffmpeg failed").strip().splitlines()
        raise AssemblyError(f"{label}: {detail[-1] if detail else 'ffmpeg failed'}")


def probe(path: Path) -> dict:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=width,height,avg_frame_rate,nb_read_frames,codec_name,pix_fmt:format=duration,nb_streams",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssemblyError(f"ffprobe failed for {path.name}")
    return json.loads(completed.stdout)


def extract_frame(source: Path, dest: Path, when: float) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{when:.3f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(dest),
        ],
        label=f"extract {dest.name}",
    )
    return dest


def encode_still(image: Path, dest: Path, duration: float, *, punch: float = 1.0) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    width = int(UI_W * punch)
    height = int(UI_H * punch)
    x = (WIDTH - width) // 2
    y = (HEIGHT - height) // 2
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-t",
            f"{duration:.4f}",
            "-i",
            str(image),
            "-vf",
            f"scale={width}:{height}:flags=lanczos,pad={WIDTH}:{HEIGHT}:{x}:{y}:color={FRAME},fps={FPS},format=yuv420p",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        label=f"still {dest.name}",
    )
    return dest


def encode_video(
    source: Path,
    dest: Path,
    *,
    start: float,
    duration: float,
    punch: float = 1.0,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    width = int(UI_W * punch)
    height = int(UI_H * punch)
    x = (WIDTH - width) // 2
    y = (HEIGHT - height) // 2
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{start:.4f}",
            "-t",
            f"{duration:.4f}",
            "-i",
            str(source),
            "-vf",
            f"fps={FPS},scale={width}:{height}:flags=lanczos,pad={WIDTH}:{HEIGHT}:{x}:{y}:color={FRAME},format=yuv420p",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        label=f"video {dest.name}",
    )
    return dest


def concat_clips(clips: list[Path], dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    listing = dest.with_suffix(".txt")
    listing.write_text("".join(f"file '{clip.resolve()}'\n" for clip in clips), encoding="utf-8")
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(FPS),
            "-an",
            str(dest),
        ],
        label=f"concat {dest.name}",
    )
    return dest


def force_duration(source: Path, dest: Path, duration: float) -> Path:
    """Trim or freeze-tail a clip to an exact duration at 30 fps."""
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-vf",
            f"tpad=stop_mode=clone:stop_duration=20,trim=duration={duration:.4f},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        label=f"duration {dest.name}",
    )
    return dest


def apply_overlay(source: Path, overlay: Path, dest: Path) -> Path:
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-i",
            str(overlay),
            "-filter_complex",
            "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        label=f"overlay {dest.name}",
    )
    return dest


def encode_image_video(image: Path, dest: Path, duration: float, *, fade_in: bool = False) -> Path:
    filters = [f"fps={FPS}", "format=yuv420p"]
    if fade_in:
        filters.append(f"fade=t=in:st=0:d={FADE:.4f}")
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-loop",
            "1",
            "-framerate",
            str(FPS),
            "-t",
            f"{duration:.4f}",
            "-i",
            str(image),
            "-vf",
            ",".join(filters),
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(dest),
        ],
        label=f"card {dest.name}",
    )
    return dest


def architecture_clip(dest: Path, duration: float) -> Path:
    frames_dir = GRAPHICS_DIR / "architecture"
    frames_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for revealed in range(0, len(ARCHITECTURE_STEPS) + 1):
        frame = frames_dir / f"step_{revealed:02d}.png"
        render_architecture_frame(frame, revealed)
        files.append(frame)
    listing = frames_dir / "concat.txt"
    lines = []
    # Title card, then one step every 8 frames (0.2667s), then hold the complete card.
    # Shot list uses an 8-frame stagger. For a 17-second card, hold each
    # revealed step longer so the sequence is readable rather than a flash.
    step_hold = 1.15
    lines.append(f"file '{files[0].resolve()}'\n")
    lines.append("duration 0.800\n")
    for frame in files[1:]:
        lines.append(f"file '{frame.resolve()}'\n")
        lines.append(f"duration {step_hold:.4f}\n")
    lines.append(f"file '{files[-1].resolve()}'\n")
    listing.write_text("".join(lines), encoding="utf-8")
    raw = dest.with_name(dest.stem + "_raw.mp4")
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-vf",
            f"fps={FPS},format=yuv420p",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-an",
            str(raw),
        ],
        label="architecture concat",
    )
    return force_duration(raw, dest, duration)


def scene_with_overlay(parts: list[Path], dest: Path, duration: float, kicker: str, caption: str) -> Path:
    joined = dest.with_name(dest.stem + "_joined.mp4")
    concat_clips(parts, joined)
    sized = dest.with_name(dest.stem + "_sized.mp4")
    force_duration(joined, sized, duration)
    overlay = GRAPHICS_DIR / f"{dest.stem}_overlay.png"
    render_overlay(overlay, kicker=kicker, caption=caption)
    return apply_overlay(sized, overlay, dest)


def build_scenes() -> list[Path]:
    GRAPHICS_DIR.mkdir(parents=True, exist_ok=True)
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    stills = TMP_DIR / "stills"
    stills.mkdir(exist_ok=True)

    webm = {name: SCENES_DIR / f"{name}.webm" for name in (
        "01_empty_workspace",
        "02_upload_page",
        "03_sample_agreement",
        "04_extraction_lifecycle",
        "05_results_overview",
        "06_notice_period",
        "07_license_grant",
        "08_run_details",
    )}
    png = {name: SCENES_DIR / f"{name}.png" for name in webm}

    empty_rest = extract_frame(webm["01_empty_workspace"], stills / "empty_rest.png", 0.08)
    progress = extract_frame(webm["03_sample_agreement"], stills / "progress.png", 1.60)
    results_top = extract_frame(webm["05_results_overview"], stills / "results_top.png", 0.40)
    results_fields = extract_frame(webm["05_results_overview"], stills / "results_fields.png", 1.70)
    notice_quote = extract_frame(webm["06_notice_period"], stills / "notice_quote.png", 3.40)
    license_open = extract_frame(webm["07_license_grant"], stills / "license_open.png", 2.40)
    run_open = extract_frame(webm["08_run_details"], stills / "run_open.png", 3.80)
    upload_hold = extract_frame(webm["02_upload_page"], stills / "upload_hold.png", 1.40)

    opening_png = render_opening(GRAPHICS_DIR / "opening.png")
    closing_png = render_closing(GRAPHICS_DIR / "closing.png")

    clips: list[Path] = []
    extra = FADE

    # 1. Opening
    opening = encode_image_video(
        opening_png,
        TMP_DIR / "01_opening.mp4",
        TIMELINE[0][1] + extra,
        fade_in=True,
    )
    clips.append(opening)

    # 2. Empty workspace: 3s rest, play cursor move, hold on Add a contract.
    workspace_parts = [
        encode_still(empty_rest, TMP_DIR / "02a_rest.mp4", 3.2),
        encode_video(webm["01_empty_workspace"], TMP_DIR / "02b_move.mp4", start=0.05, duration=4.70),
        encode_still(png["01_empty_workspace"], TMP_DIR / "02c_hold.mp4", 10.0),
    ]
    clips.append(
        scene_with_overlay(
            workspace_parts,
            TMP_DIR / "02_workspace.mp4",
            TIMELINE[1][1] + extra,
            "Workspace",
            "Local workspace",
        )
    )

    # 3. Upload: hold the drop zone, move to the sample button, click once.
    # Do not return to the upload page after the click.
    upload_parts = [
        encode_still(upload_hold, TMP_DIR / "03a_hold.mp4", 6.0),
        encode_video(webm["02_upload_page"], TMP_DIR / "03b_arrive.mp4", start=1.10, duration=2.50),
        encode_still(png["02_upload_page"], TMP_DIR / "03c_button.mp4", 5.0),
        encode_video(webm["03_sample_agreement"], TMP_DIR / "03d_click.mp4", start=0.35, duration=1.15),
    ]
    clips.append(
        scene_with_overlay(
            upload_parts,
            TMP_DIR / "03_upload.mp4",
            TIMELINE[2][1] + extra,
            "Add contract",
            "Fictional sample: Lumen Harbor Software Services Agreement",
        )
    )

    # 4. Extraction: real progress frame, then dissolve-like hold into results.
    extraction_parts = [
        encode_video(webm["03_sample_agreement"], TMP_DIR / "04a_progress_motion.mp4", start=1.30, duration=0.90),
        encode_still(progress, TMP_DIR / "04b_progress_hold.mp4", 6.5),
        encode_still(results_top, TMP_DIR / "04c_results.mp4", 9.5),
    ]
    clips.append(
        scene_with_overlay(
            extraction_parts,
            TMP_DIR / "04_extraction.mp4",
            TIMELINE[3][1] + extra,
            "Extraction",
            "API stores the PDF  ·  Worker parses and extracts",
        )
    )

    # 5. Results: fact cards, then the captured scroll, then a field-list hold.
    results_parts = [
        encode_still(results_top, TMP_DIR / "05a_facts.mp4", 5.0),
        encode_video(webm["05_results_overview"], TMP_DIR / "05b_scroll.mp4", start=0.35, duration=2.20),
        encode_still(results_fields, TMP_DIR / "05c_fields.mp4", 18.5),
    ]
    clips.append(
        scene_with_overlay(
            results_parts,
            TMP_DIR / "05_results.mp4",
            TIMELINE[4][1] + extra,
            "Review",
            "13 extracted fields",
        )
    )

    # 6. Notice Period: scroll to the card, then hold the captured quote.
    # Keep scale at 100 percent so the rail and caption stay clear of the quote.
    notice_parts = [
        encode_video(webm["06_notice_period"], TMP_DIR / "06a_scroll.mp4", start=0.55, duration=3.20),
        encode_still(png["06_notice_period"], TMP_DIR / "06b_quote.mp4", 18.0),
        encode_still(notice_quote, TMP_DIR / "06c_warning.mp4", 8.0),
    ]
    clips.append(
        scene_with_overlay(
            notice_parts,
            TMP_DIR / "06_notice.mp4",
            TIMELINE[5][1] + extra,
            "Evidence",
            "Quote found  ·  Value not in quote  ·  Semantic support not evaluated",
        )
    )

    # 7. License Grant
    license_parts = [
        encode_video(webm["07_license_grant"], TMP_DIR / "07a_open.mp4", start=0.50, duration=3.60),
        encode_still(license_open, TMP_DIR / "07b_hold.mp4", 9.0),
    ]
    clips.append(
        scene_with_overlay(
            license_parts,
            TMP_DIR / "07_license.mp4",
            TIMELINE[6][1] + extra,
            "Absence",
            "License Grant  ·  Not found",
        )
    )

    # 8. Run details
    run_parts = [
        encode_video(webm["08_run_details"], TMP_DIR / "08a_open.mp4", start=0.45, duration=4.10),
        encode_still(run_open, TMP_DIR / "08b_hold.mp4", 8.5),
    ]
    clips.append(
        scene_with_overlay(
            run_parts,
            TMP_DIR / "08_run_details.mp4",
            TIMELINE[7][1] + extra,
            "Run details",
            "Demo run  ·  Not a live model benchmark",
        )
    )

    # 9. Architecture
    clips.append(architecture_clip(TMP_DIR / "09_architecture.mp4", TIMELINE[8][1] + extra))

    # 10. Closing, no extra fade tail.
    clips.append(encode_image_video(closing_png, TMP_DIR / "10_closing.mp4", TIMELINE[9][1]))
    return clips


def xfade_master(clips: list[Path], dest: Path) -> Path:
    durations = [float(probe(clip)["format"]["duration"]) for clip in clips]
    inputs: list[str] = []
    for clip in clips:
        inputs.extend(["-i", str(clip)])
    filters = []
    last = "[0:v]"
    accumulated = 0.0
    for index in range(1, len(clips)):
        accumulated += durations[index - 1]
        offset = accumulated - index * FADE
        current = f"[v{index}]"
        filters.append(
            f"{last}[{index}:v]xfade=transition=fade:duration={FADE:.4f}:offset={offset:.4f}{current}"
        )
        last = current
    filter_complex = ";".join(filters)
    predicted = sum(durations) - (len(clips) - 1) * FADE
    print("xfade predicted duration", round(predicted, 3), "clip durations", [round(d, 3) for d in durations])
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            last,
            "-t",
            "160",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-preset",
            PRESET,
            "-crf",
            CRF,
            "-pix_fmt",
            "yuv420p",
            "-profile:v",
            "high",
            "-movflags",
            "+faststart",
            "-an",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            str(dest),
        ],
        label="master xfade",
    )
    return dest


def extract_review_frames(master: Path) -> None:
    review = TMP_DIR / "review"
    review.mkdir(exist_ok=True)
    times = [0.5, 11.8, 12.4, 20.0, 29.4, 36.0, 44.4, 52.0, 60.4, 72.0, 85.4, 99.0, 113.4, 120.0, 125.4, 137.4, 145.0, 157.0, 159.5]
    for t in times:
        extract_frame(master, review / f"t{int(round(t * 100)):05d}.png", t)
    # Contact sheet: one frame every two seconds.
    thumbs = TMP_DIR / "thumbs"
    thumbs.mkdir(exist_ok=True)
    run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(master),
            "-vf",
            "fps=0.5,scale=192:108,tile=10x8",
            "-frames:v",
            "1",
            str(CONTACT_PATH),
        ],
        label="contact sheet",
    )


def write_report(master: Path, info: dict, gaps: list[str]) -> None:
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    lines = [
        "# S10.4 silent master assembly report",
        "",
        f"- Output: `{master}`",
        f"- Duration: {duration:.3f}s (target 160.000s)",
        f"- Resolution: {stream.get('width')}×{stream.get('height')}",
        f"- Frame rate: {stream.get('avg_frame_rate')}",
        f"- Codec: {stream.get('codec_name')} {stream.get('pix_fmt')}",
        f"- Audio: none",
        "",
        "## Timeline",
        "",
        "| Time | Scene | Source |",
        "| --- | --- | --- |",
        "| 00:00–00:12 | Opening | Editor card |",
        "| 00:12–00:29 | Empty workspace | `01_empty_workspace` plus still holds |",
        "| 00:29–00:44 | Upload | `02_upload_page` and the sample click from `03_sample_agreement` |",
        "| 00:44–01:00 | Extraction | Progress frames from `03_sample_agreement`, then results |",
        "| 01:00–01:25 | Results | `05_results_overview` |",
        "| 01:25–01:53 | Notice Period | `06_notice_period` with a 100 percent quote hold |",
        "| 01:53–02:05 | License Grant | `07_license_grant` |",
        "| 02:05–02:17 | Run details | `08_run_details` |",
        "| 02:17–02:34 | Architecture | Editor card |",
        "| 02:34–02:40 | Closing | Editor card |",
        "",
        "## Footage notes",
        "",
        "- Playwright recordings are 1440×900 at 25 fps. They are placed on a 1920×1080 dark frame and conformed to 30 fps.",
        "- Independent scene recordings begin with a brief workspace load. Those frames were trimmed.",
        "- Offline extraction is faster than the 16-second lifecycle slot. The real progress page was held, then dissolved to the real results page. The job was not slowed down and no fake status animation was added.",
        "- Where a slot is longer than the source recording, the extra time is a still hold of a captured frame, not stretched motion.",
        "",
        "## Architecture claims",
        "",
        "- Seven implemented serving-path steps.",
        "- OCR not implemented in production.",
        "- Semantic entailment not evaluated.",
        "- Official CUAD test split remains sealed and unscored.",
        "- Frozen 82-contract development experiment mentioned without F1 figures or a model winner.",
        "",
        "## Gaps and limitations",
        "",
    ]
    if gaps:
        lines.extend(f"- {gap}" for gap in gaps)
    else:
        lines.append("- None beyond the documented extraction-speed hold.")
    lines.extend(
        [
            "",
            "## Validation",
            "",
            f"- Duration within 0.05s of 160: {'yes' if abs(duration - 160) <= 0.05 else 'NO'}",
            f"- 1920×1080: {'yes' if stream.get('width') == 1920 and stream.get('height') == 1080 else 'NO'}",
            "- Contact sheet: `video/output/silent_master_contact_sheet.png`",
            "- Boundary frames: `video/tmp/assembly/review/`",
        ]
    )
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if shutil.disk_usage(REPO_ROOT).free < 400 * 1024 * 1024:
        raise AssemblyError("less than 400 MiB of disk space is free")
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    GRAPHICS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    clips = build_scenes()
    print("scene clips ready", len(clips))
    xfade_master(clips, MASTER_PATH)
    info = probe(MASTER_PATH)
    extract_review_frames(MASTER_PATH)
    gaps = [
        "Scene 4 source progress is under two seconds. The assembled scene holds the real Extracting terms frame, then cuts to the real review page.",
        "Application slots are longer than the Playwright recordings. Extra time is still holds of captured UI, not fabricated interaction.",
        "Playwright videos are 25 fps; duplicated frames are used to reach 30 fps.",
    ]
    write_report(MASTER_PATH, info, gaps)
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    print("silent master written", MASTER_PATH)
    print(f"duration {duration:.3f}s {stream.get('width')}x{stream.get('height')} {stream.get('avg_frame_rate')}")
    if abs(duration - 160) > 0.08:
        raise AssemblyError(f"duration is {duration:.3f}s, not 160s")
    if stream.get("width") != 1920 or stream.get("height") != 1080:
        raise AssemblyError("master is not 1920x1080")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssemblyError as exc:
        print(f"S10.4 assembly failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
