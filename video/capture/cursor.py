"""Subtle in-page cursor overlay that does not change application layout."""

from __future__ import annotations

from playwright.sync_api import BrowserContext, Locator, Page

CURSOR_SCRIPT = """
(() => {
  const install = () => {
    if (document.getElementById("ciq-capture-cursor")) return;
    const cursor = document.createElement("div");
    cursor.id = "ciq-capture-cursor";
    cursor.setAttribute("aria-hidden", "true");
    cursor.style.cssText = [
      "position:fixed",
      "left:24px",
      "top:24px",
      "width:16px",
      "height:16px",
      "margin-left:-8px",
      "margin-top:-8px",
      "border-radius:50%",
      "border:2px solid rgba(27,40,38,0.88)",
      "background:rgba(255,255,255,0.42)",
      "box-shadow:0 0 0 1px rgba(255,255,255,0.75)",
      "pointer-events:none",
      "z-index:2147483647",
    ].join(";");
    document.documentElement.appendChild(cursor);
  };
  const move = (event) => {
    const cursor = document.getElementById("ciq-capture-cursor");
    if (!cursor) return;
    cursor.style.left = event.clientX + "px";
    cursor.style.top = event.clientY + "px";
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", install, { once: true });
  } else {
    install();
  }
  document.addEventListener("mousemove", move, true);
})();
"""


def install_cursor(target: Page | BrowserContext) -> None:
    target.add_init_script(CURSOR_SCRIPT)


def ensure_cursor(page: Page) -> None:
    page.evaluate(CURSOR_SCRIPT)


def move_to(page: Page, locator: Locator, *, steps: int = 28) -> None:
    locator.scroll_into_view_if_needed()
    box = locator.bounding_box()
    if box is None:
        raise RuntimeError("cursor target is not visible")
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    page.mouse.move(x, y, steps=steps)


def park(page: Page) -> None:
    page.mouse.move(48, 48, steps=12)
