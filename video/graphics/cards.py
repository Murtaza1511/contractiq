"""Render opening, closing, and architecture cards from the product palette."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1920, 1080
DARK = (27, 40, 38, 255)
PAPER = (244, 240, 232, 255)
ACCENT = (31, 79, 72, 255)
INK = (28, 25, 23, 255)
MUTED = (168, 178, 174, 255)
CREAM = (244, 240, 232, 255)
WARN = (138, 59, 18, 255)

IOWAN = "/System/Library/Fonts/Supplemental/Iowan Old Style.ttc"
PALATINO = "/System/Library/Fonts/Palatino.ttc"
AVENIR = "/System/Library/Fonts/Avenir Next.ttc"


def font(path: str, size: int, index: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size=size, index=index)


def title_font(size: int) -> ImageFont.FreeTypeFont:
    try:
        return font(IOWAN, size, 0)
    except OSError:
        return font(PALATINO, size, 0)


def title_bold(size: int) -> ImageFont.FreeTypeFont:
    try:
        return font(IOWAN, size, 1)
    except OSError:
        return font(PALATINO, size, 2)


def sans(size: int, *, medium: bool = False) -> ImageFont.FreeTypeFont:
    return font(AVENIR, size, 5 if medium else 7)


def dark_canvas() -> Image.Image:
    return Image.new("RGBA", (WIDTH, HEIGHT), DARK)


def draw_mark(draw: ImageDraw.ImageDraw, x: int, y: int) -> None:
    draw.rounded_rectangle((x, y, x + 36, y + 36), radius=8, fill=ACCENT)
    mark = sans(16, medium=True)
    draw.text((x + 18, y + 17), "CQ", font=mark, fill=CREAM, anchor="mm")


def render_opening(path: Path) -> Path:
    image = dark_canvas()
    draw = ImageDraw.Draw(image)
    # Brand mark sits well above the wordmark. A previous 4 px accent bar at
    # y=470 shared x=160 with "ContractIQ" and cut through the C (text bbox
    # top is y=454 at this size). Do not draw any horizontal rule through type.
    draw_mark(draw, 160, 392)
    draw.text((160, 520), "ContractIQ", font=title_font(92), fill=CREAM, anchor="ls")
    draw.text(
        (160, 600),
        "Evidence-Grounded Contract Intelligence",
        font=sans(28),
        fill=PAPER,
        anchor="ls",
    )
    draw.text(
        (160, 668),
        "Fictional sample  ·  Offline demonstration",
        font=sans(18),
        fill=MUTED,
        anchor="ls",
    )
    image.convert("RGB").save(path, "PNG")
    return path


def render_closing(path: Path) -> Path:
    image = dark_canvas()
    draw = ImageDraw.Draw(image)
    draw_mark(draw, 160, 408)
    draw.text((160, 536), "ContractIQ", font=title_font(92), fill=CREAM, anchor="ls")
    draw.text(
        (160, 616),
        "Evidence-Grounded Contract Intelligence",
        font=sans(28),
        fill=PAPER,
        anchor="ls",
    )
    draw.text(
        (160, 684),
        "Offline demonstration  ·  Not legal advice",
        font=sans(18),
        fill=MUTED,
        anchor="ls",
    )
    image.convert("RGB").save(path, "PNG")
    return path


def render_problem(path: Path) -> Path:
    image = dark_canvas()
    draw = ImageDraw.Draw(image)
    draw.text((160, 368), "THE HARD PART", font=sans(16, medium=True), fill=ACCENT, anchor="ls")
    draw.text((160, 440), "Extraction is easy.", font=title_font(52), fill=CREAM, anchor="ls")
    draw.text((160, 512), "Trust is the hard part.", font=title_font(52), fill=CREAM, anchor="ls")
    draw.text(
        (160, 610),
        "A model-generated answer is not automatically trustworthy.",
        font=sans(22),
        fill=PAPER,
        anchor="ls",
    )
    draw.text(
        (160, 662),
        "Offline demonstration. Semantic support is not evaluated.",
        font=sans(16),
        fill=MUTED,
        anchor="ls",
    )
    image.convert("RGB").save(path, "PNG")
    return path


ARCHITECTURE_STEPS = (
    ("PDF ingestion", "FastAPI upload and job"),
    ("Page-aware parsing", "pypdfium2 page text"),
    ("Context construction", "Full-document context"),
    ("Provider-neutral model call", "OpenRouter or offline demonstration provider"),
    ("Structured Pydantic output", "Schema 1.0.0"),
    ("Deterministic evidence verification", "Quote existence and lexical support"),
    ("Stored extraction results", "SQLite result"),
)


def render_architecture_frame(path: Path, revealed: int) -> Path:
    image = dark_canvas()
    draw = ImageDraw.Draw(image)
    draw.text((160, 88), "SERVING PATH", font=sans(16, medium=True), fill=ACCENT, anchor="ls")
    draw.text((160, 136), "From PDF to stored evidence", font=title_font(42), fill=CREAM, anchor="ls")
    draw.text(
        (160, 184),
        "The API stores the file. The worker parses, calls a provider, validates, and checks quotes.",
        font=sans(18),
        fill=MUTED,
        anchor="ls",
    )

    top = 250
    row = 74
    for index, (label, detail) in enumerate(ARCHITECTURE_STEPS):
        y = top + index * row
        visible = index < revealed
        number_fill = ACCENT if visible else (40, 56, 53, 255)
        label_fill = CREAM if visible else (48, 64, 61, 255)
        detail_fill = MUTED if visible else (42, 56, 54, 255)
        draw.ellipse((160, y + 8, 188, y + 36), outline=number_fill, width=2)
        draw.text((174, y + 22), str(index + 1), font=sans(13, medium=True), fill=number_fill, anchor="mm")
        if index < len(ARCHITECTURE_STEPS) - 1:
            draw.line((174, y + 36, 174, y + row + 8), fill=number_fill, width=1)
        draw.text((216, y + 10), label, font=sans(22, medium=True), fill=label_fill, anchor="ls")
        draw.text((216, y + 40), detail, font=sans(16), fill=detail_fill, anchor="ls")

    if revealed >= len(ARCHITECTURE_STEPS):
        draw.rectangle((160, 790, 1760, 791), fill=(48, 64, 61, 255))
        draw.text(
            (160, 832),
            "OCR and semantic entailment are not on this path. The official CUAD test split stays sealed.",
            font=sans(17),
            fill=MUTED,
            anchor="ls",
        )
        draw.text(
            (160, 874),
            "Published scores are from the frozen 82-contract development experiment, not a production benchmark.",
            font=sans(16),
            fill=(120, 132, 128, 255),
            anchor="ls",
        )
    image.convert("RGB").save(path, "PNG")
    return path


def render_overlay(
    path: Path,
    *,
    kicker: str = "",
    caption: str = "",
) -> Path:
    image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if kicker:
        draw.text((248, 42), kicker, font=sans(16, medium=True), fill=CREAM, anchor="ls")
    if caption:
        # Caption sits in the lower margin so it does not cover product copy.
        draw.rectangle((220, 1008, 1700, 1054), fill=(27, 40, 38, 230))
        draw.text((240, 1031), caption, font=sans(18), fill=CREAM, anchor="ls")
    image.save(path, "PNG")
    return path
