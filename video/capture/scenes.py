"""Deterministic scene capture against the live ContractIQ workspace."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import Browser, Page, expect

from capture import cursor, selectors as sel


class CaptureError(RuntimeError):
    """A required scene could not be captured from the live UI."""


@dataclass
class SceneResult:
    scene_id: str
    order: int
    title: str
    url: str
    video: str
    still: str
    assertions: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "scene_id": self.scene_id,
            "order": self.order,
            "title": self.title,
            "url": self.url,
            "video": self.video,
            "still": self.still,
            "assertions": self.assertions,
            "limitations": self.limitations,
        }
        payload.update(self.extra)
        return payload


@dataclass
class CaptureState:
    base_url: str
    extraction_id: str | None = None
    document_filename: str | None = None
    lifecycle_progress_visible: bool = False


def _wait_app(page: Page) -> None:
    expect(page.locator(sel.PAGE_TITLE)).to_be_visible()
    expect(page.locator(sel.RAIL)).to_be_visible()
    expect(page.locator(sel.SESSION_STATUS)).to_have_text("")
    cursor.ensure_cursor(page)


def _assert_no_secrets(page: Page) -> None:
    body = page.locator("body").inner_text()
    forbidden = (".demo-api-key", "OPENROUTER_API_KEY", "generation_id")
    for marker in forbidden:
        if marker in body:
            raise CaptureError(f"page content includes forbidden marker: {marker}")


def _hold(page: Page, milliseconds: int) -> None:
    page.wait_for_timeout(milliseconds)


def _field_card(page: Page, field_id: str):
    return page.locator(sel.FIELD_CARD).filter(has=page.get_by_text(field_id, exact=True))


def capture_empty_workspace(page: Page, state: CaptureState) -> SceneResult:
    page.goto(f"{state.base_url}/#/", wait_until="domcontentloaded")
    _wait_app(page)
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.EMPTY_TITLE)
    expect(page.get_by_text(sel.EMPTY_COPY)).to_be_visible()
    expect(page.locator(sel.ADD_CONTRACT)).to_be_visible()
    expect(page.locator(sel.RUN_SAMPLE)).to_be_visible()
    if page.get_by_text(sel.SAMPLE_FILENAME).count():
        raise CaptureError("empty workspace still lists the sample document")
    _assert_no_secrets(page)
    cursor.park(page)
    _hold(page, 1800)
    cursor.move_to(page, page.locator(sel.ADD_CONTRACT))
    _hold(page, 700)
    return SceneResult(
        scene_id="01_empty_workspace",
        order=1,
        title="Empty workspace",
        url=page.url,
        video="",
        still="",
        assertions=[
            "title is Your contracts",
            "empty-state sentence is visible",
            "Add a contract and Try a sample agreement are visible",
            "sample filename is absent",
            "left rail is visible",
        ],
    )


def capture_upload_page(page: Page, state: CaptureState) -> SceneResult:
    page.goto(f"{state.base_url}/#/", wait_until="domcontentloaded")
    _wait_app(page)
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.EMPTY_TITLE)
    cursor.move_to(page, page.locator(sel.ADD_CONTRACT))
    page.locator(sel.ADD_CONTRACT).click()
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.UPLOAD_TITLE)
    expect(page.locator(sel.DROPZONE)).to_be_visible()
    expect(page.locator(sel.UPLOAD_SAMPLE)).to_be_visible()
    expect(page.get_by_role("heading", name="Drop a PDF here")).to_be_visible()
    _assert_no_secrets(page)
    _hold(page, 1600)
    cursor.move_to(page, page.locator(sel.UPLOAD_SAMPLE))
    _hold(page, 800)
    return SceneResult(
        scene_id="02_upload_page",
        order=2,
        title="Upload page",
        url=page.url,
        video="",
        still="",
        assertions=[
            "title is Bring a contract into your workspace",
            "drop zone is visible",
            "Use sample agreement is visible",
        ],
    )


def capture_sample_interaction(page: Page, state: CaptureState) -> SceneResult:
    page.goto(f"{state.base_url}/#/upload", wait_until="domcontentloaded")
    _wait_app(page)
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.UPLOAD_TITLE)
    sample = page.locator(sel.UPLOAD_SAMPLE)
    expect(sample).to_be_visible()
    cursor.move_to(page, sample)
    _hold(page, 600)
    sample.click()
    page.wait_for_function(
        """() => {
            const hash = location.hash || "";
            const title = document.getElementById("page-title")?.textContent || "";
            const routed = hash.includes("/extractions/") || hash.includes("/results/");
            const titled = title === "Extracting terms" || title === "Your contract is ready to review";
            return routed && titled;
        }""",
        timeout=20000,
    )
    hash_value = page.evaluate("() => location.hash")
    extraction_id = hash_value.rstrip("/").split("/")[-1]
    if not extraction_id:
        raise CaptureError("sample interaction did not produce an extraction id")
    state.extraction_id = extraction_id
    title = page.locator(sel.PAGE_TITLE).inner_text()
    if title not in {sel.PROGRESS_TITLE, sel.RESULTS_TITLE}:
        raise CaptureError(f"unexpected title after sample click: {title}")
    _assert_no_secrets(page)
    _hold(page, 1200)
    return SceneResult(
        scene_id="03_sample_agreement",
        order=3,
        title="Use sample agreement",
        url=page.url,
        video="",
        still="",
        assertions=[
            "Use sample agreement was clicked once",
            "application routed to extraction or results",
            f"extraction id captured",
        ],
        extra={"extraction_id": extraction_id, "title_after_click": title},
    )


def capture_lifecycle(page: Page, state: CaptureState) -> SceneResult:
    if not state.extraction_id:
        raise CaptureError("lifecycle capture requires an extraction id")
    page.goto(
        f"{state.base_url}/#/extractions/{state.extraction_id}",
        wait_until="domcontentloaded",
    )
    _wait_app(page)
    page.wait_for_function(
        """() => {
            const title = document.getElementById("page-title")?.textContent || "";
            return title === "Extracting terms" || title === "Your contract is ready to review";
        }""",
        timeout=15000,
    )
    limitations: list[str] = []
    progress_visible = False
    title = page.locator(sel.PAGE_TITLE).inner_text()
    if title == sel.PROGRESS_TITLE:
        progress_visible = True
        try:
            expect(page.get_by_text(sel.SAMPLE_FILENAME)).to_be_visible(timeout=1500)
            for status in sel.PROGRESS_STATUSES:
                if page.locator(sel.PAGE_TITLE).inner_text() != sel.PROGRESS_TITLE:
                    limitations.append(
                        "The progress page was visible only briefly. "
                        "The real transition to results was captured; the job was not slowed down."
                    )
                    break
                expect(page.get_by_text(status, exact=True).first).to_be_visible(timeout=800)
            if page.get_by_text("Could not finish").count() or page.get_by_text("Outcome uncertain").count():
                raise CaptureError("extraction lifecycle entered a failed state")
            if page.locator(sel.PAGE_TITLE).inner_text() == sel.PROGRESS_TITLE:
                _hold(page, 800)
        except CaptureError:
            raise
        except Exception:
            if page.locator(sel.PAGE_TITLE).inner_text() != sel.RESULTS_TITLE:
                raise CaptureError("progress page content disappeared before results were ready")
            limitations.append(
                "The progress page was visible only briefly. "
                "The real transition to results was captured; the job was not slowed down."
            )
    elif title == sel.RESULTS_TITLE:
        limitations.append(
            "Extraction completed before the progress page could be held. "
            "The real transition was captured; the progress screen was not faked."
        )
    else:
        raise CaptureError(f"unexpected lifecycle title: {title}")

    page.wait_for_function(
        """() => (location.hash || "").includes("/results/")""",
        timeout=60000,
    )
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.RESULTS_TITLE)
    expect(page.get_by_text(sel.SAMPLE_FILENAME)).to_be_visible()
    state.document_filename = sel.SAMPLE_FILENAME
    state.lifecycle_progress_visible = progress_visible
    _assert_no_secrets(page)
    _hold(page, 1000)
    return SceneResult(
        scene_id="04_extraction_lifecycle",
        order=4,
        title="Extraction lifecycle",
        url=page.url,
        video="",
        still="",
        assertions=[
            "sample filename is visible",
            "extraction reached Your contract is ready to review",
            "failed and outcome-unknown states were absent",
        ],
        limitations=limitations,
        extra={"progress_page_visible": progress_visible},
    )


def capture_results_overview(page: Page, state: CaptureState) -> SceneResult:
    if not state.extraction_id:
        raise CaptureError("results capture requires an extraction id")
    page.goto(
        f"{state.base_url}/#/results/{state.extraction_id}",
        wait_until="domcontentloaded",
    )
    _wait_app(page)
    expect(page.locator(sel.PAGE_TITLE)).to_have_text(sel.RESULTS_TITLE)
    expect(page.get_by_role("heading", name=sel.SAMPLE_FILENAME)).to_be_visible()
    expect(page.locator(".fact").filter(has_text="Effective date")).to_contain_text("March 15, 2026")
    expect(page.locator(".fact").filter(has_text="Governing law")).to_contain_text("Delaware")
    expect(page.locator(".fact").filter(has_text="Expiration")).to_contain_text("March 14, 2028")
    expect(page.locator(".fact").filter(has_text="Parties")).to_contain_text("Northline Analytics LLC")
    cards = page.locator(sel.FIELD_CARD)
    expect(cards).to_have_count(sel.FIELD_COUNT)
    names = [cards.nth(index).locator("summary span").first.inner_text() for index in range(sel.FIELD_COUNT)]
    if names != list(sel.FIELD_ORDER):
        raise CaptureError(f"field order mismatch: {names}")
    expect(page.get_by_role("heading", name="Extracted terms")).to_be_visible()
    _assert_no_secrets(page)
    _hold(page, 1400)
    page.mouse.wheel(0, 420)
    _hold(page, 700)
    page.mouse.wheel(0, 420)
    _hold(page, 700)
    page.mouse.wheel(0, -840)
    _hold(page, 500)
    return SceneResult(
        scene_id="05_results_overview",
        order=5,
        title="Results overview and thirteen fields",
        url=page.url,
        video="",
        still="",
        assertions=[
            "title is Your contract is ready to review",
            "sample filename is visible",
            "fact cards include March 15, 2026, Delaware, and March 14, 2028",
            "exactly 13 field cards are present in product order",
        ],
        extra={"field_names": names},
    )


def capture_notice_period(page: Page, state: CaptureState) -> SceneResult:
    if not state.extraction_id:
        raise CaptureError("Notice Period capture requires an extraction id")
    page.goto(
        f"{state.base_url}/#/results/{state.extraction_id}",
        wait_until="domcontentloaded",
    )
    _wait_app(page)
    card = _field_card(page, sel.NOTICE_FIELD)
    expect(card).to_be_visible()
    card.scroll_into_view_if_needed()
    if card.get_attribute("open") is None:
        card.locator("summary").click()
    expect(card).to_contain_text(sel.NOTICE_VALUE)
    expect(card).to_contain_text(sel.NOTICE_QUOTE)
    expect(card).to_contain_text(sel.NOTICE_QUOTE_FOUND)
    expect(card).to_contain_text(sel.NOTICE_VALUE_NOT_IN_QUOTE)
    expect(card).to_contain_text(sel.NOTICE_SEMANTIC)
    quote = card.locator("blockquote.quote")
    expect(quote).to_be_visible()
    _assert_no_secrets(page)
    cursor.move_to(page, quote)
    _hold(page, 1800)
    warning = card.get_by_text(sel.NOTICE_VALUE_NOT_IN_QUOTE)
    cursor.move_to(page, warning)
    _hold(page, 1800)
    return SceneResult(
        scene_id="06_notice_period",
        order=6,
        title="Notice Period evidence",
        url=page.url,
        video="",
        still="",
        assertions=[
            "value is 60 days",
            "quote contains sixty (60) days",
            "Quote found is visible",
            "Value does not appear in the quote is visible",
            "Semantic support not evaluated is visible",
        ],
    )


def capture_license_grant(page: Page, state: CaptureState) -> SceneResult:
    if not state.extraction_id:
        raise CaptureError("License Grant capture requires an extraction id")
    page.goto(
        f"{state.base_url}/#/results/{state.extraction_id}",
        wait_until="domcontentloaded",
    )
    _wait_app(page)
    card = _field_card(page, sel.LICENSE_FIELD)
    expect(card).to_be_visible()
    card.scroll_into_view_if_needed()
    summary = card.locator("summary")
    expect(summary).to_contain_text(sel.LICENSE_NOT_FOUND)
    expect(summary).to_contain_text(sel.LICENSE_NO_CLAUSE)
    if card.get_attribute("open") is None:
        cursor.move_to(page, summary)
        summary.click()
    expect(card.get_by_text("No evidence quote was returned for this term.")).to_be_visible()
    _assert_no_secrets(page)
    _hold(page, 1800)
    return SceneResult(
        scene_id="07_license_grant",
        order=7,
        title="License Grant not found",
        url=page.url,
        video="",
        still="",
        assertions=[
            "License Grant is Not found",
            "No supporting clause returned is visible",
            "No evidence quote was returned for this term.",
        ],
    )


def capture_run_details(page: Page, state: CaptureState) -> SceneResult:
    if not state.extraction_id:
        raise CaptureError("Run details capture requires an extraction id")
    page.goto(
        f"{state.base_url}/#/results/{state.extraction_id}",
        wait_until="domcontentloaded",
    )
    _wait_app(page)
    details = page.locator(sel.RUN_DETAILS)
    summary = page.locator(sel.RUN_DETAILS_SUMMARY)
    details.scroll_into_view_if_needed()
    expect(summary).to_have_text("Run details")
    if details.get_attribute("open") is None:
        cursor.move_to(page, summary)
        summary.click()
    page.evaluate(
        """() => {
            const panel = document.querySelector("details.run-details");
            if (panel) panel.scrollIntoView({ block: "end", inline: "nearest" });
        }"""
    )
    run_type = details.locator("p").filter(has_text="Run type")
    provider = details.locator("p").filter(has_text="Provider")
    actual_model = details.locator("p").filter(has_text="Actual model")
    parser = details.locator("p").filter(has_text="Parser")
    schema = details.locator("p").filter(has_text="Schema")
    expect(run_type).to_contain_text(sel.RUN_TYPE)
    expect(provider).to_contain_text(sel.PROVIDER_LABEL)
    expect(actual_model).to_contain_text(sel.ACTUAL_MODEL)
    expect(parser).to_contain_text(sel.PARSER)
    expect(schema).to_contain_text(sel.SCHEMA)
    expect(run_type).to_be_in_viewport()
    expect(provider).to_be_in_viewport()
    expect(actual_model).to_be_in_viewport()
    expect(parser).to_be_in_viewport()
    expect(schema).to_be_in_viewport()
    _assert_no_secrets(page)
    _hold(page, 2000)
    return SceneResult(
        scene_id="08_run_details",
        order=8,
        title="Run details",
        url=page.url,
        video="",
        still="",
        assertions=[
            "Demo run is visible",
            "offline-demo is visible",
            "contractiq-offline-demo is visible",
            "pypdfium2 5.15.2 is visible",
            "Schema 1.0.0 is visible",
        ],
    )


SCENE_FUNCS: list[Callable[[Page, CaptureState], SceneResult]] = [
    capture_empty_workspace,
    capture_upload_page,
    capture_sample_interaction,
    capture_lifecycle,
    capture_results_overview,
    capture_notice_period,
    capture_license_grant,
    capture_run_details,
]


def record_scene(
    browser: Browser,
    *,
    tmp_dir: Path,
    output_dir: Path,
    capture_fn: Callable[[Page, CaptureState], SceneResult],
    state: CaptureState,
) -> SceneResult:
    scene_tmp = tmp_dir / capture_fn.__name__
    if scene_tmp.exists():
        shutil.rmtree(scene_tmp)
    scene_tmp.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(
        viewport=sel.VIEWPORT,
        device_scale_factor=sel.DEVICE_SCALE_FACTOR,
        record_video_dir=str(scene_tmp),
        record_video_size=sel.VIEWPORT,
        locale="en-US",
        color_scheme="light",
        reduced_motion="no-preference",
    )
    cursor.install_cursor(context)
    page = context.new_page()
    page_errors: list[str] = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    result: SceneResult | None = None
    try:
        result = capture_fn(page, state)
        if page_errors:
            raise CaptureError("browser page errors: " + "; ".join(page_errors))
        still_path = output_dir / f"{result.scene_id}.png"
        page.screenshot(path=str(still_path), full_page=False)
        result.still = str(still_path)
        result.url = page.url
    finally:
        video = page.video
        context.close()
        if result is not None and video is not None:
            source = Path(video.path())
            target = output_dir / f"{result.scene_id}.webm"
            if target.exists():
                target.unlink()
            shutil.move(str(source), str(target))
            result.video = str(target)
    if result is None:
        raise CaptureError(f"{capture_fn.__name__} did not return a scene result")
    metadata_path = output_dir / f"{result.scene_id}.json"
    metadata_path.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
    return result
