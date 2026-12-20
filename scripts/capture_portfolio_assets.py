"""S11.2: cursor-free README screenshots, banner PNG, and video poster.

Does not reset showcase-demo or video-studio. Does not inject the capture cursor.
Does not upload or copy the final master into docs/.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "docs" / "assets"
SHOTS = ASSETS / "screenshots"
VIDEO_MASTER = REPO / "video" / "output" / "contractiq-recruiter-master-v2.mp4"
VIDEO_STUDIO = REPO / "data" / "video-studio"
EMPTY_DIR = REPO / "data" / "readme-empty"
PYTHON = REPO / ".venv" / "bin" / "python"

DARK = (27, 40, 38)
PAPER = (244, 240, 232)
ACCENT = (31, 79, 72)
MUTED = (168, 178, 174)
CREAM = (244, 240, 232)

VIEWPORT = {"width": 1440, "height": 900}
DSF = 2
PUBLISH_SIZE = (1440, 900)


def title_font(size: int) -> ImageFont.FreeTypeFont:
    for path, index in (
        ("/System/Library/Fonts/Supplemental/Iowan Old Style.ttc", 0),
        ("/System/Library/Fonts/Palatino.ttc", 0),
    ):
        try:
            return ImageFont.truetype(path, size=size, index=index)
        except OSError:
            continue
    return ImageFont.load_default()


def sans(size: int, *, medium: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(
        "/System/Library/Fonts/Avenir Next.ttc",
        size=size,
        index=5 if medium else 7,
    )


def save_screenshot(page, dest: Path) -> None:
    raw = dest.with_suffix(".raw.png")
    page.screenshot(path=str(raw), type="png", animations="disabled")
    image = Image.open(raw).convert("RGB")
    if image.size != PUBLISH_SIZE:
        image = image.resize(PUBLISH_SIZE, Image.Resampling.LANCZOS)
    image.save(dest, "PNG", optimize=True)
    raw.unlink(missing_ok=True)


def wait_health(port: int, attempts: int = 40) -> None:
    url = f"http://127.0.0.1:{port}/health"
    last = ""
    for _ in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                payload = json.loads(response.read().decode())
            if payload.get("status") == "ok":
                return
            last = str(payload)
        except Exception as exc:
            last = str(exc)
        time.sleep(0.25)
    raise RuntimeError(f"port {port} never became healthy: {last}")


def start_showcase(data_dir: Path, port: int) -> None:
    import subprocess

    completed = subprocess.run(
        [
            str(PYTHON),
            "-m",
            "contractiq.showcase",
            "start",
            "--detach",
            "--port",
            str(port),
            "--data-dir",
            str(data_dir),
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr or completed.stdout or "showcase start failed")
    wait_health(port)


def stop_showcase(data_dir: Path) -> None:
    import subprocess

    subprocess.run(
        [str(PYTHON), "-m", "contractiq.showcase", "stop", "--data-dir", str(data_dir)],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
    )


def chrome_page(playwright):
    browser = playwright.chromium.launch(
        channel="chrome",
        headless=True,
        args=["--hide-scrollbars"],
    )
    context = browser.new_context(
        viewport=VIEWPORT,
        device_scale_factor=DSF,
        color_scheme="light",
    )
    page = context.new_page()
    return browser, page


def capture_empty(page) -> None:
    page.goto("http://127.0.0.1:8767/#/", wait_until="networkidle")
    page.locator("#page-title").wait_for()
    body = page.locator("body").inner_text()
    if "Your workspace is empty" not in body:
        raise RuntimeError("empty workspace copy was not visible")
    if ".demo-api-key" in body or "OPENROUTER_API_KEY" in body:
        raise RuntimeError("secret marker on empty workspace")
    save_screenshot(page, SHOTS / "01-empty-workspace.png")


def capture_video_studio(page) -> None:
    base = "http://127.0.0.1:8766"
    page.goto(f"{base}/#/", wait_until="networkidle")
    page.locator("#page-title").wait_for()
    body = page.locator("body").inner_text()
    if "lumen_harbor_services_agreement.pdf" not in body:
        raise RuntimeError("video-studio dashboard does not list the sample")
    if "Your workspace is empty" in body:
        raise RuntimeError("video-studio dashboard is empty; sample was expected")
    save_screenshot(page, SHOTS / "02-workspace-dashboard.png")

    page.goto(f"{base}/#/upload", wait_until="networkidle")
    page.get_by_role("heading", name="Bring a contract into your workspace").wait_for()
    page.locator("#upload-sample").wait_for()
    save_screenshot(page, SHOTS / "03-upload.png")

    review = page.locator("a", has_text="Review").first
    page.goto(f"{base}/#/", wait_until="networkidle")
    page.locator("a", has_text="Review").first.wait_for()
    href = page.locator("a", has_text="Review").first.get_attribute("href")
    if not href or "/results/" not in href:
        raise RuntimeError(f"dashboard Review link unexpected: {href}")
    extraction_id = href.rstrip("/").split("/")[-1]

    page.goto(f"{base}/#/results/{extraction_id}", wait_until="networkidle")
    page.get_by_role("heading", name="Your contract is ready to review").wait_for()
    page.get_by_text("Needs a closer look").wait_for()
    save_screenshot(page, SHOTS / "04-results-overview.png")

    notice = page.locator("details.field-card").filter(
        has=page.get_by_text("Notice Period To Terminate Renewal", exact=True)
    )
    notice.scroll_into_view_if_needed()
    if notice.get_attribute("open") is None:
        notice.locator("summary").click()
    notice.get_by_text("sixty (60) days").wait_for()
    notice.get_by_text("Value does not appear in the quote").wait_for()
    notice.get_by_text("Semantic support not evaluated").wait_for()
    save_screenshot(page, SHOTS / "05-notice-period.png")

    license_card = page.locator("details.field-card").filter(
        has=page.get_by_text("License Grant", exact=True)
    )
    license_card.scroll_into_view_if_needed()
    if license_card.get_attribute("open") is None:
        license_card.locator("summary").click()
    license_card.get_by_text("No evidence quote was returned for this term.").wait_for()
    save_screenshot(page, SHOTS / "06-license-grant.png")

    details = page.locator("details.run-details")
    details.scroll_into_view_if_needed()
    if details.get_attribute("open") is None:
        details.locator("summary").click()
    page.evaluate(
        """() => {
            const panel = document.querySelector("details.run-details");
            if (panel) panel.scrollIntoView({ block: "end", inline: "nearest" });
        }"""
    )
    details.get_by_text("Demo run").wait_for()
    details.get_by_text("contractiq-offline-demo").wait_for()
    details.get_by_text("pypdfium2 5.15.2").wait_for()
    save_screenshot(page, SHOTS / "07-run-details.png")


def render_banner_png(path: Path) -> None:
    width, height = 1600, 500
    image = Image.new("RGB", (width, height), DARK)
    draw = ImageDraw.Draw(image)
    # Ruled-page motif on the right, very quiet.
    for index in range(8):
        y = 90 + index * 42
        draw.line((1080, y, 1488, y), fill=(40, 56, 53), width=1)
    draw.rounded_rectangle((1080, 78, 1496, 422), radius=10, outline=(48, 64, 61), width=1)
    draw.rectangle((1080, 78, 1110, 422), fill=ACCENT)
    draw.line((160, 236, 208, 236), fill=ACCENT, width=3)
    draw.text((160, 268), "ContractIQ", font=title_font(64), fill=CREAM, anchor="ls")
    draw.text(
        (160, 328),
        "Evidence-Grounded Contract Intelligence",
        font=sans(24),
        fill=PAPER,
        anchor="ls",
    )
    draw.text(
        (160, 376),
        "Extract  ·  Quote  ·  Verify",
        font=sans(16),
        fill=MUTED,
        anchor="ls",
    )
    image.save(path, "PNG", optimize=True)


def write_banner_svg(path: Path) -> None:
    path.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="500" viewBox="0 0 1600 500" role="img" aria-label="ContractIQ — Evidence-Grounded Contract Intelligence">
  <rect width="1600" height="500" fill="#1b2826"/>
  <g fill="none" stroke="#283834" stroke-width="1">
    <line x1="1080" y1="90" x2="1488" y2="90"/>
    <line x1="1080" y1="132" x2="1488" y2="132"/>
    <line x1="1080" y1="174" x2="1488" y2="174"/>
    <line x1="1080" y1="216" x2="1488" y2="216"/>
    <line x1="1080" y1="258" x2="1488" y2="258"/>
    <line x1="1080" y1="300" x2="1488" y2="300"/>
    <line x1="1080" y1="342" x2="1488" y2="342"/>
    <line x1="1080" y1="384" x2="1488" y2="384"/>
  </g>
  <rect x="1080" y="78" width="416" height="344" rx="10" fill="none" stroke="#30403d"/>
  <rect x="1080" y="78" width="30" height="344" fill="#1f4f48"/>
  <rect x="160" y="234" width="48" height="3" fill="#1f4f48"/>
  <text x="160" y="278" fill="#f4f0e8" font-family="Iowan Old Style, Palatino, Palatino Linotype, serif" font-size="64">ContractIQ</text>
  <text x="160" y="328" fill="#f4f0e8" font-family="Avenir Next, Segoe UI, Helvetica, sans-serif" font-size="24">Evidence-Grounded Contract Intelligence</text>
  <text x="160" y="376" fill="#a8b2ae" font-family="Avenir Next, Segoe UI, Helvetica, sans-serif" font-size="16">Extract  ·  Quote  ·  Verify</text>
</svg>
""",
        encoding="utf-8",
    )


def render_video_poster(path: Path) -> None:
    """16:9 poster from the cursor-free results overview, not from the video master."""
    source = SHOTS / "04-results-overview.png"
    if not source.is_file():
        raise RuntimeError("results overview screenshot is missing")
    shot = Image.open(source).convert("RGB")
    if shot.size != (1440, 900):
        shot = shot.resize((1440, 900), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (1920, 1080), DARK)
    canvas.paste(shot, (240, 24))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((240, 940, 1680, 943), fill=ACCENT)
    draw.text((240, 982), "ContractIQ", font=title_font(36), fill=CREAM, anchor="ls")
    draw.text(
        (240, 1024),
        "Evidence-Grounded Contract Intelligence",
        font=sans(18),
        fill=PAPER,
        anchor="ls",
    )
    draw.text((240, 1056), "Product walkthrough  ·  1:42", font=sans(15), fill=MUTED, anchor="ls")
    canvas.save(path, "PNG", optimize=True)


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)

    started_empty = False
    started_studio = False
    try:
        start_showcase(EMPTY_DIR, 8767)
        started_empty = True
        start_showcase(VIDEO_STUDIO, 8766)
        started_studio = True
        with sync_playwright() as playwright:
            browser, page = chrome_page(playwright)
            try:
                capture_empty(page)
                capture_video_studio(page)
            finally:
                browser.close()
    finally:
        if started_empty:
            stop_showcase(EMPTY_DIR)
        if started_studio:
            stop_showcase(VIDEO_STUDIO)

    write_banner_svg(ASSETS / "contractiq-banner.svg")
    render_banner_png(ASSETS / "contractiq-banner.png")
    render_video_poster(ASSETS / "contractiq-video-poster.png")

    print("wrote", ASSETS)
    for path in sorted(ASSETS.rglob("*")):
        if path.is_file():
            print(f"  {path.relative_to(REPO)}  {path.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
