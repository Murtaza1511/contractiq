"""Realistic desktop pointer overlay for Playwright recordings.

Playwright's Chrome recordings do not include the operating-system cursor.
This overlay follows recorded mouse coordinates so the product film shows a
standard arrow pointer, not a round capture dot.
"""

from __future__ import annotations

import math
import random

from playwright.sync_api import BrowserContext, Locator, Page

# Tip of the arrow sits at (0, 0) of the overlay so left/top track clientX/Y.
CURSOR_SCRIPT = r"""
(() => {
  const ARROW = `<svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
    <path d="M1.2 1.2 L1.2 22.6 L7.1 16.8 L11.9 27.2 L15.6 25.6 L10.6 15.1 L19.2 15.1 Z"
      fill="#f7f7f5" stroke="#1a1c1b" stroke-width="1.35" stroke-linejoin="round"/>
  </svg>`;
  const HAND = `<svg width="22" height="26" viewBox="0 0 22 26" aria-hidden="true">
    <path d="M7.2 11.4 V3.4 c0-1 .8-1.7 1.7-1.7 s1.7.7 1.7 1.7 v8
      M10.6 11.2 V2.6 c0-1 .8-1.7 1.7-1.7 s1.7.7 1.7 1.7 v8.6
      M14 11.4 V4.4 c0-1 .8-1.7 1.7-1.7 s1.7.7 1.7 1.7 v9.2
      M17.4 12.2 V8.2 c0-1 .8-1.7 1.7-1.7 s1.6.7 1.6 1.7 v8.6
      c0 5.4-3.4 9.2-9.2 9.2 c-4.6 0-7.4-3.2-7.4-7.6 V13.2
      c0-1 .8-1.7 1.7-1.7 s1.7.7 1.7 1.7 v1.4"
      fill="#f7f7f5" stroke="#1a1c1b" stroke-width="1.25"
      stroke-linejoin="round" stroke-linecap="round"/>
  </svg>`;
  const install = () => {
    if (document.getElementById("ciq-capture-cursor")) return;
    const style = document.createElement("style");
    style.id = "ciq-capture-cursor-style";
    style.textContent = `
      html, body, * { cursor: none !important; }
      #ciq-capture-cursor {
        position: fixed;
        left: 48px;
        top: 48px;
        width: 28px;
        height: 28px;
        pointer-events: none;
        z-index: 2147483647;
        transform-origin: 1px 1px;
        filter: drop-shadow(0 1px 1px rgba(0,0,0,0.28));
        transition: transform 70ms ease;
      }
      #ciq-capture-cursor.is-hand { width: 22px; height: 26px; }
      #ciq-capture-cursor.is-down { transform: scale(0.88); }
      #ciq-capture-cursor svg { display: block; }
    `;
    document.documentElement.appendChild(style);
    const cursor = document.createElement("div");
    cursor.id = "ciq-capture-cursor";
    cursor.setAttribute("aria-hidden", "true");
    cursor.innerHTML = ARROW;
    document.documentElement.appendChild(cursor);
    window.__ciqCursorSvgs = { arrow: ARROW, hand: HAND };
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


def _ease_in_out(t: float) -> float:
    if t < 0.5:
        return 4.0 * t * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def _cursor_xy(page: Page) -> tuple[float, float]:
    point = page.evaluate(
        """() => {
          const cursor = document.getElementById("ciq-capture-cursor");
          if (!cursor) return {x: 48, y: 48};
          return {
            x: parseFloat(cursor.style.left) || 48,
            y: parseFloat(cursor.style.top) || 48,
          };
        }"""
    )
    return float(point["x"]), float(point["y"])


def _set_shape(page: Page, shape: str) -> None:
    page.evaluate(
        """(shape) => {
          const cursor = document.getElementById("ciq-capture-cursor");
          const svgs = window.__ciqCursorSvgs;
          if (!cursor || !svgs) return;
          if (shape === "hand") {
            cursor.classList.add("is-hand");
            cursor.innerHTML = svgs.hand;
          } else {
            cursor.classList.remove("is-hand");
            cursor.innerHTML = svgs.arrow;
          }
        }""",
        shape,
    )


def _is_clickable(locator: Locator) -> bool:
    return bool(
        locator.evaluate(
            """el => {
              const node = el.closest("button, a, summary, [role='button'], input[type='button'], input[type='submit']");
              return !!node;
            }"""
        )
    )


def move_to(page: Page, locator: Locator, *, steps: int | None = None) -> None:
    locator.scroll_into_view_if_needed()
    box = locator.bounding_box()
    if box is None:
        raise RuntimeError("cursor target is not visible")
    ensure_cursor(page)
    start_x, start_y = _cursor_xy(page)
    # Land inside the control, not on a mathematically perfect center.
    target_x = box["x"] + box["width"] * random.uniform(0.38, 0.62)
    target_y = box["y"] + box["height"] * random.uniform(0.40, 0.60)
    dx = target_x - start_x
    dy = target_y - start_y
    distance = math.hypot(dx, dy)
    count = steps if steps is not None else max(16, min(44, int(distance / 13.0)))
    # Slight perpendicular drift that dies at both ends.
    wobble = random.uniform(-1.6, 1.6)
    nx = -dy / distance if distance else 0.0
    ny = dx / distance if distance else 0.0
    interval = max(7, min(16, int(280 / max(1, count))))
    for index in range(1, count + 1):
        t = _ease_in_out(index / count)
        falloff = math.sin(math.pi * t)
        x = start_x + dx * t + nx * wobble * falloff
        y = start_y + dy * t + ny * wobble * falloff
        page.mouse.move(x, y, steps=1)
        page.wait_for_timeout(interval)
    if _is_clickable(locator):
        _set_shape(page, "hand")
    else:
        _set_shape(page, "arrow")


def click(page: Page, locator: Locator) -> None:
    move_to(page, locator)
    page.wait_for_timeout(random.randint(150, 260))
    page.evaluate(
        """() => {
          const cursor = document.getElementById("ciq-capture-cursor");
          if (cursor) cursor.classList.add("is-down");
        }"""
    )
    page.mouse.down()
    page.wait_for_timeout(random.randint(55, 90))
    page.mouse.up()
    page.evaluate(
        """() => {
          const cursor = document.getElementById("ciq-capture-cursor");
          if (cursor) cursor.classList.remove("is-down");
        }"""
    )
    page.wait_for_timeout(random.randint(90, 170))


def park(page: Page) -> None:
    ensure_cursor(page)
    _set_shape(page, "arrow")
    start_x, start_y = _cursor_xy(page)
    dest_x, dest_y = 46.0 + random.uniform(-4, 6), 44.0 + random.uniform(-3, 5)
    for index in range(1, 15):
        t = _ease_in_out(index / 14)
        page.mouse.move(start_x + (dest_x - start_x) * t, start_y + (dest_y - start_y) * t, steps=1)
        page.wait_for_timeout(10)
