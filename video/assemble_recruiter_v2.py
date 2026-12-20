"""Assemble the S13.2 recruiter silent master.

Writes contractiq-recruiter-silent-v2.mp4. Does not overwrite v1 recruiter
or S10.4/S10.5 masters.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

VIDEO_ROOT = Path(__file__).resolve().parent
if str(VIDEO_ROOT) not in sys.path:
    sys.path.insert(0, str(VIDEO_ROOT))

import assemble as asm
from graphics.cards import render_closing, render_opening, render_problem

TARGET = 102.0
FADE_FRAMES = 8
FADE = FADE_FRAMES / asm.FPS
TMP = VIDEO_ROOT / "tmp" / "recruiter_v2"
GRAPHICS = TMP / "graphics"
SILENT = VIDEO_ROOT / "output" / "contractiq-recruiter-silent-v2.mp4"
REPORT = VIDEO_ROOT / "output" / "recruiter_v2_editing_report.md"
CONTACT = VIDEO_ROOT / "output" / "recruiter_v2_silent_contact_sheet.png"

# On-screen durations after xfade. Sum is TARGET.
TIMELINE = (
    ("01_opening", 6.0),
    ("02_problem", 4.5),
    ("03_workspace", 8.0),
    ("04_upload", 7.5),
    ("05_extraction", 8.0),
    ("06_results", 14.5),
    ("07_notice", 18.5),
    ("08_license", 8.0),
    ("09_run_details", 7.0),
    ("10_architecture", 14.5),
    ("11_closing", 5.5),
)


def encode_card_push(
    image: Path,
    dest: Path,
    duration: float,
    *,
    zoom_end: float = 1.03,
    fade_in: bool = False,
) -> Path:
    frames = max(1, int(round(duration * asm.FPS)))
    z_inc = (zoom_end - 1.0) / max(1, frames - 1)
    vf = (
        f"scale=1990:1120:flags=lanczos,"
        f"zoompan=z='min(zoom+{z_inc:.10f},{zoom_end})':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s=1920x1080:fps={asm.FPS},"
        "format=yuv420p"
    )
    if fade_in:
        vf += f",fade=t=in:st=0:d={FADE:.4f}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    asm.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-loop",
            "1",
            "-framerate",
            str(asm.FPS),
            "-t",
            f"{duration:.4f}",
            "-i",
            str(image),
            "-vf",
            vf,
            "-r",
            str(asm.FPS),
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
        label=f"push {dest.name}",
    )
    return dest


def xfade_master(clips: list[Path], dest: Path, duration: float) -> Path:
    durations = [float(asm.probe(clip)["format"]["duration"]) for clip in clips]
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
    predicted = sum(durations) - (len(clips) - 1) * FADE
    print("xfade predicted duration", round(predicted, 3), "clip durations", [round(d, 3) for d in durations])
    asm.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            last,
            "-t",
            f"{duration:.4f}",
            "-r",
            str(asm.FPS),
            "-c:v",
            "libx264",
            "-preset",
            asm.PRESET,
            "-crf",
            asm.CRF,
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
        label="recruiter v2 xfade",
    )
    return dest


def build_scenes() -> list[Path]:
    GRAPHICS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    stills = TMP / "stills"
    stills.mkdir(exist_ok=True)

    webm = {
        name: asm.SCENES_DIR / f"{name}.webm"
        for name in (
            "01_empty_workspace",
            "02_upload_page",
            "03_sample_agreement",
            "04_extraction_lifecycle",
            "05_results_overview",
            "06_notice_period",
            "07_license_grant",
            "08_run_details",
        )
    }
    png = {name: asm.SCENES_DIR / f"{name}.png" for name in webm}
    missing = [str(path) for path in list(webm.values()) + list(png.values()) if not path.is_file()]
    if missing:
        raise asm.AssemblyError("missing scene assets:\n" + "\n".join(missing))

    empty_rest = asm.extract_frame(webm["01_empty_workspace"], stills / "empty_rest.png", 0.08)
    progress = asm.extract_frame(webm["03_sample_agreement"], stills / "progress.png", 2.12)
    results_top = asm.extract_frame(webm["05_results_overview"], stills / "results_top.png", 0.40)
    results_fields = asm.extract_frame(webm["05_results_overview"], stills / "results_fields.png", 1.70)
    notice_quote = asm.extract_frame(webm["06_notice_period"], stills / "notice_quote.png", 3.60)
    license_open = asm.extract_frame(webm["07_license_grant"], stills / "license_open.png", 2.60)
    run_open = asm.extract_frame(webm["08_run_details"], stills / "run_open.png", 3.40)
    upload_hold = asm.extract_frame(webm["02_upload_page"], stills / "upload_hold.png", 1.50)

    opening_png = render_opening(GRAPHICS / "opening.png")
    problem_png = render_problem(GRAPHICS / "problem.png")
    closing_png = render_closing(GRAPHICS / "closing.png")

    clips: list[Path] = []
    extra = FADE

    clips.append(
        encode_card_push(
            opening_png,
            TMP / "01_opening.mp4",
            TIMELINE[0][1] + extra,
            zoom_end=1.024,
            fade_in=True,
        )
    )
    clips.append(
        asm.encode_image_video(
            problem_png,
            TMP / "02_problem.mp4",
            TIMELINE[1][1] + extra,
            fade_in=False,
        )
    )

    workspace_parts = [
        asm.encode_still(empty_rest, TMP / "03a_rest.mp4", 0.40),
        asm.encode_video(webm["01_empty_workspace"], TMP / "03b_move.mp4", start=0.08, duration=3.10),
        asm.encode_still(png["01_empty_workspace"], TMP / "03c_hold.mp4", 3.4),
    ]
    clips.append(
        asm.scene_with_overlay(
            workspace_parts,
            TMP / "03_workspace.mp4",
            TIMELINE[2][1] + extra,
            "Workspace",
            "",
        )
    )

    upload_parts = [
        asm.encode_still(upload_hold, TMP / "04a_hold.mp4", 1.20),
        asm.encode_video(webm["02_upload_page"], TMP / "04b_arrive.mp4", start=1.00, duration=2.20),
        asm.encode_still(png["02_upload_page"], TMP / "04c_button.mp4", 1.70),
        asm.encode_video(webm["03_sample_agreement"], TMP / "04d_click.mp4", start=0.85, duration=1.20),
    ]
    clips.append(
        asm.scene_with_overlay(
            upload_parts,
            TMP / "04_upload.mp4",
            TIMELINE[3][1] + extra,
            "Add contract",
            "Fictional sample",
        )
    )

    extraction_parts = [
        asm.encode_video(webm["03_sample_agreement"], TMP / "05a_progress_motion.mp4", start=1.95, duration=0.85),
        asm.encode_still(progress, TMP / "05b_progress_hold.mp4", 2.70),
        asm.encode_still(results_top, TMP / "05c_results.mp4", 4.60),
    ]
    clips.append(
        asm.scene_with_overlay(
            extraction_parts,
            TMP / "05_extraction.mp4",
            TIMELINE[4][1] + extra,
            "",
            "A model proposes. Code verifies.",
        )
    )

    results_parts = [
        asm.encode_still(results_top, TMP / "06a_facts.mp4", 3.00),
        asm.encode_video(webm["05_results_overview"], TMP / "06b_scroll.mp4", start=0.35, duration=2.00),
        asm.encode_still(results_fields, TMP / "06c_fields.mp4", 9.80),
    ]
    clips.append(
        asm.scene_with_overlay(
            results_parts,
            TMP / "06_results.mp4",
            TIMELINE[5][1] + extra,
            "",
            "13 contract fields",
        )
    )

    notice_parts = [
        asm.encode_video(webm["06_notice_period"], TMP / "07a_scroll.mp4", start=0.45, duration=3.10),
        asm.encode_still(png["06_notice_period"], TMP / "07b_quote.mp4", 10.20),
        asm.encode_still(notice_quote, TMP / "07c_warning.mp4", 5.50),
    ]
    clips.append(
        asm.scene_with_overlay(
            notice_parts,
            TMP / "07_notice.mp4",
            TIMELINE[6][1] + extra,
            "Evidence",
            "Quote found. Value not in the quote.",
        )
    )

    license_parts = [
        asm.encode_video(webm["07_license_grant"], TMP / "08a_open.mp4", start=0.40, duration=3.30),
        asm.encode_still(license_open, TMP / "08b_hold.mp4", 5.00),
    ]
    clips.append(
        asm.scene_with_overlay(
            license_parts,
            TMP / "08_license.mp4",
            TIMELINE[7][1] + extra,
            "",
            "Not found",
        )
    )

    run_parts = [
        asm.encode_video(webm["08_run_details"], TMP / "09a_open.mp4", start=0.40, duration=3.40),
        asm.encode_still(run_open, TMP / "09b_hold.mp4", 3.80),
    ]
    clips.append(
        asm.scene_with_overlay(
            run_parts,
            TMP / "09_run_details.mp4",
            TIMELINE[8][1] + extra,
            "",
            "Offline demonstration",
        )
    )

    clips.append(
        asm.architecture_clip(
            TMP / "10_architecture.mp4",
            TIMELINE[9][1] + extra,
            step_hold=1.22,
            title_hold=0.45,
        )
    )
    clips.append(encode_card_push(closing_png, TMP / "11_closing.mp4", TIMELINE[10][1], zoom_end=1.018, fade_in=False))
    return clips


def write_report(master: Path, info: dict) -> None:
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    lines = [
        "# S13.2 recruiter v2 editing report",
        "",
        f"- Silent output: `{master}`",
        f"- Duration: {duration:.3f}s (target {TARGET:.3f}s)",
        "- Mix writes `contractiq-recruiter-master-v2-rebuild.mp4` when the approved v2 hash is already on disk.",
        "- Older 160s and recruiter v1 masters are not required.",
        f"- Resolution: {stream.get('width')}×{stream.get('height')}",
        f"- Frame rate: {stream.get('avg_frame_rate')}",
        f"- Codec: {stream.get('codec_name')} {stream.get('pix_fmt')}",
        "- Audio: none (muxed separately)",
        "",
        "## Creative audit of v1 (110s recruiter master)",
        "",
        "| Time | Scene | Issue |",
        "| --- | --- | --- |",
        "| 00:00–00:06.5 | Opening | Wordmark C already clean. Third line overcrowded. |",
        "| 00:06.5–00:11 | Problem | Differentiator copy was long; stacked three explanation lines. |",
        "| 00:11–00:19.5 | Workspace | Round-dot overlay; hold after hover was slightly long. |",
        "| 00:19.5–00:27.5 | Upload | Round dot sat on “Use sample agreement” and covered the label. |",
        "| 00:27.5–00:36 | Extraction | Caption restated verification; progress hold readable. |",
        "| 00:36–00:52 | Results | 13-field hold longer than needed for a recruiter cut. |",
        "| 00:52–01:12 | Notice Period | Hero beat. Caption listed all three evidence facts at once. |",
        "| 01:12–01:20.5 | License Grant | Clear “Not found”. Keep. |",
        "| 01:20.5–01:28.5 | Run details | Verbose provider identifiers in overlay. |",
        "| 01:28.5–01:44.5 | Architecture | Four-line limits footer. |",
        "| 01:44.5–01:50 | Closing | Wordmark C already clean. |",
        "",
        "## v2 timeline",
        "",
        "| Time | Scene | Edit |",
        "| --- | --- | --- |",
        "| 00:00–00:06 | Opening | Clean wordmark. Shorter disclosure. |",
        "| 00:06–00:10.5 | Problem | Extraction is easy. Trust is the hard part. |",
        "| 00:10.5–00:18.5 | Workspace | Arrow pointer to Add a contract. |",
        "| 00:18.5–00:26 | Upload | Real click on Use sample agreement. |",
        "| 00:26–00:34 | Extraction | A model proposes. Code verifies. |",
        "| 00:34–00:48.5 | Results | 13 fields. Shorter field-list hold. |",
        "| 00:48.5–01:07 | Notice Period | Hero beat. Quote found. Value not in the quote. |",
        "| 01:07–01:15 | License Grant | Not found. |",
        "| 01:15–01:22 | Run details | Offline demonstration only. |",
        "| 01:22–01:36.5 | Architecture | Seven steps. Two-line limits. |",
        "| 01:36.5–01:42 | Closing | Clean wordmark. |",
        "",
        "## Cursor",
        "",
        "- Playwright does not record the OS pointer. `video/capture/cursor.py` overlays a white arrow with a dark outline at recorded mouse coordinates.",
        "- Clickable controls switch to a hand pointer. Movement uses ease-in-out with slight path variation.",
        "- Round-dot overlay removed.",
        "",
        "## Text removed or rewritten",
        "",
        "- Opening: dropped “Local workspace” from the third line.",
        "- Problem: replaced stacked differentiator paragraphs with two title lines plus one claim.",
        "- Overlays: removed “Quote found · Value not in quote · Semantic support not evaluated”, “Demo run · Offline provider · Not live inference”, “License Grant · Not found — not invented”.",
        "- Architecture footer: two honest limits instead of four.",
        "",
        "## Claims preserved",
        "",
        "- Offline demonstration / fictional sample.",
        "- Semantic support is not evaluated.",
        "- License Grant reported as not found.",
        "- OCR and semantic entailment are not on the serving path.",
        "- Official CUAD test split stays sealed.",
        "",
        "## Validation",
        "",
        f"- Duration within 0.08s of {TARGET:.0f}: {'yes' if abs(duration - TARGET) <= 0.08 else 'NO'}",
        f"- 1920×1080: {'yes' if stream.get('width') == 1920 and stream.get('height') == 1080 else 'NO'}",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if shutil.disk_usage(VIDEO_ROOT.parent).free < 300 * 1024 * 1024:
        raise asm.AssemblyError("less than 300 MiB of disk space is free")
    asm.TMP_DIR = TMP
    asm.GRAPHICS_DIR = GRAPHICS
    asm.FADE = FADE
    TMP.mkdir(parents=True, exist_ok=True)
    GRAPHICS.mkdir(parents=True, exist_ok=True)
    clips = build_scenes()
    print("recruiter v2 clips ready", len(clips))
    xfade_master(clips, SILENT, TARGET)
    info = asm.probe(SILENT)
    asm.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(SILENT),
            "-vf",
            "fps=0.5,scale=192:108,tile=10x6",
            "-frames:v",
            "1",
            str(CONTACT),
        ],
        label="recruiter v2 silent contact",
    )
    write_report(SILENT, info)
    duration = float(info["format"]["duration"])
    stream = info["streams"][0]
    print("recruiter silent v2", SILENT)
    print(f"duration {duration:.3f}s {stream.get('width')}x{stream.get('height')}")
    if abs(duration - TARGET) > 0.08:
        raise asm.AssemblyError(f"duration is {duration:.3f}s, not {TARGET}s")
    if stream.get("width") != 1920 or stream.get("height") != 1080:
        raise asm.AssemblyError("master is not 1920x1080")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except asm.AssemblyError as exc:
        print(f"S13.2 assembly failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
