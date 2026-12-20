# Portfolio assets

Local-showcase captures of the fictional Lumen Harbor sample. No live provider keys, no CUAD contracts, no desktop chrome.

| File | Source |
| --- | --- |
| `contractiq-banner.svg` | Reproducible banner source, 1600×500 |
| `contractiq-banner.png` | Raster export of the same composition |
| `contractiq-video-poster.png` | 1920×1080 still from the cursor-free results overview screenshot, letterboxed on `#1b2826`. Not a frame from the master. The MP4 is not in Git |
| `screenshots/*.png` | Playwright, Chrome, 1440×900 at 2× then downscaled, no capture cursor |

Regenerate with `scripts/capture_portfolio_assets.py`. That script starts isolated offline showcases on ports 8766 and 8767. It does not reset `data/showcase-demo` or `data/video-studio`.
