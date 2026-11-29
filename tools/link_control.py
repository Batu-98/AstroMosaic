"""Match saved star lists from unrelated sky as a false-link control for R2.

``astromosaic align PROJECT --links-only --save-stars FOLDER`` writes one
``panel-N.npz`` per panel. This tool matches every left panel against every
right panel after turning the right star field by quarter turns and centering
it in the left frame, so real star clustering and density are kept while any
true sky overlap is absent. Every accepted link is a false link.

    .venv\\Scripts\\python.exe -m tools.link_control LEFT_FOLDER RIGHT_FOLDER --focal-px 8417.5
"""

from __future__ import annotations

import argparse
import json
from math import ceil
from pathlib import Path

import numpy as np

from astromosaic.alignment.features import COVERAGE_CELL, StarList, load_star_list
from astromosaic.alignment.links import match_pair
from astromosaic.geometry.camera import LENS_PROJECTIONS, LensIntrinsics


def rotate_into_frame(
    stars: StarList, quarter_turns: int, width: int, height: int
) -> StarList | None:
    """Turn a star field clockwise by quarter turns and center it in a width x height frame.

    Stars outside the frame are dropped. Returns ``None`` when the turned field does
    not overlap the frame by at least half of its own area.
    """
    turns = quarter_turns % 4
    w, h = stars.width, stars.height
    x, y = stars.x, stars.y
    for _ in range(turns):  # clockwise quarter turn in image coordinates (y down)
        x, y, w, h = h - 1 - y, x, h, w
    ox, oy = (width - w) / 2, (height - h) / 2
    x, y = x + ox, y + oy
    # Coverage: a frame cell is valid when its center maps back onto a valid source cell.
    rows, columns = ceil(height / COVERAGE_CELL), ceil(width / COVERAGE_CELL)
    cy, cx = np.mgrid[0:rows, 0:columns]
    px = (cx + 0.5) * COVERAGE_CELL - 0.5 - ox
    py = (cy + 0.5) * COVERAGE_CELL - 0.5 - oy
    sw, sh = w, h
    for _ in range(turns):  # undo the turns: inverse of (x, y) -> (h - 1 - y, x)
        px, py, sw, sh = py, sw - 1 - px, sh, sw
    inside = (px >= 0) & (py >= 0) & (px < stars.width) & (py < stars.height)
    coverage = np.zeros((rows, columns), dtype=bool)
    sx = np.clip((px[inside] // COVERAGE_CELL).astype(np.intp), 0, stars.coverage.shape[1] - 1)
    sy = np.clip((py[inside] // COVERAGE_CELL).astype(np.intp), 0, stars.coverage.shape[0] - 1)
    coverage[inside] = stars.coverage[sy, sx]
    if np.count_nonzero(coverage) * 2 < np.count_nonzero(stars.coverage):
        return None
    keep = np.flatnonzero((x >= 0) & (y >= 0) & (x <= width - 1) & (y <= height - 1))
    return StarList(
        width,
        height,
        x[keep],
        y[keep],
        stars.flux[keep],
        stars.peak[keep],
        stars.fwhm[keep],
        stars.elongation[keep],
        coverage,
        int(np.count_nonzero(coverage)) * COVERAGE_CELL**2,
    )


def _panels(folder: Path) -> list[tuple[str, StarList]]:
    files = sorted(folder.glob("panel-*.npz"), key=lambda path: int(path.stem.split("-")[1]))
    if not files:
        raise SystemExit(f"No panel-N.npz star files in {folder}")
    return [(f"{folder.name}/{path.stem}", load_star_list(path)) for path in files]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("left", type=Path, help="Star folder whose frame and lens are used.")
    parser.add_argument("right", type=Path, help="Star folder of unrelated sky.")
    parser.add_argument("--focal-px", type=float, required=True, help="Left lens focal length.")
    parser.add_argument("--projection", choices=LENS_PROJECTIONS, default="rectilinear")
    arguments = parser.parse_args()

    rows: list[dict[str, object]] = []
    links = []
    for left_name, left in _panels(arguments.left):
        lens = LensIntrinsics(left.width, left.height, arguments.focal_px, arguments.projection)
        for right_name, right in _panels(arguments.right):
            for turns in range(4):
                turned = rotate_into_frame(right, turns, left.width, left.height)
                if turned is None:
                    continue
                for first, second, names in (
                    (left, turned, (left_name, right_name)),
                    (turned, left, (right_name, left_name)),
                ):
                    link = match_pair(0, 1, first, second, lens)
                    links.append(link)
                    rows.append(
                        {
                            "panels": names,
                            "quarter_turns": turns,
                            "accepted": link.accepted,
                            "reason": link.reason,
                            "inliers": link.inliers,
                            "expected_chance": round(link.expected_chance, 1),
                            "residual_p95_px": link.residual_p95_px,
                        }
                    )
    false_links = sum(link.accepted for link in links)
    margins = [
        link.inliers / float(link.reason.split(", ")[1].split()[0])
        for link in links
        if not link.accepted and link.reason.endswith("needed")
    ]
    print(
        json.dumps(
            {
                "pairs": len(rows),
                "false_links": false_links,
                "max_inlier_fraction_of_threshold": round(max(margins), 3) if margins else None,
                "results": rows,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
