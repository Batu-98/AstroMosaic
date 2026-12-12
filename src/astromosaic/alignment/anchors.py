"""Catalog anchors: fix a star-linked frame on the sky from plate solves.

This is steps 1 and 2 of the
[reorientation plan, Section 5.3](../../../docs/core_base_update.md#53-multi-anchor-sky-placement).
A plate solve of one panel, either a saved WCS sidecar or an ASTAP solve of a
central crop, gives an *anchor candidate*: the rotation that takes the frame's
rays to the sky. The candidate passes the correctness check when the solve fits
the frame's lens model on the central crop. All candidates of a frame describe
the same rotation when they are right, so a candidate that disagrees with the
majority is rejected. The accepted candidates fix the frame on the sky together.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import atan, degrees, radians, tan
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera, fit_rotation

FloatArray = NDArray[np.float64]
type AnchorSource = Literal["wcs-sidecar", "astap-crop", "wide-pattern"]
ANCHOR_SOURCES: tuple[AnchorSource, ...] = ("wcs-sidecar", "astap-crop", "wide-pattern")

# A TAN model fits a wide-angle lens on a crop of about this size (Q-044 nine-tile control).
ANCHOR_FIELD_DEG = 20.0
# Correct panaroma1 solves fit the adjusted lens at 0.4-3.1 px RMS on the crop.
MAX_FIT_PX = 4.0
# A wide-pattern candidate is already verified against chance by its star matches; its fit
# measures the frame's lens model, which catalog matching refines once the frame is anchored.
MAX_PATTERN_FIT_PX = 8.0

# Correct panaroma1 solves agree within 0.12 degrees; a wrong solve is off by degrees.
AGREEMENT_DEG = 0.5
_GRID = 9


def fit_limit_px(source: AnchorSource) -> float:
    return MAX_PATTERN_FIT_PX if source == "wide-pattern" else MAX_FIT_PX


def central_crop(lens: LensIntrinsics, field_deg: float = ANCHOR_FIELD_DEG) -> Region:
    """The window of about ``field_deg`` on its long side around the principal point."""
    long_side = max(lens.width, lens.height)
    size = min(long_side, round(2 * lens.focal_px * tan(radians(field_deg) / 2)))
    width = min(lens.width, round(size * lens.width / long_side))
    height = min(lens.height, round(size * lens.height / long_side))
    px, py = lens.principal_point
    x = int(np.clip(round(px - width / 2), 0, lens.width - width))
    y = int(np.clip(round(py - height / 2), 0, lens.height - height))
    return Region(x, y, width, height)


def crop_field_height_deg(lens: LensIntrinsics, window: Region) -> float:
    return degrees(2 * atan(window.height / 2 / lens.focal_px))


@dataclass(frozen=True, slots=True)
class AnchorCandidate:
    """One plate solve expressed as the rotation from frame rays to the sky."""

    panel: int  # zero-based project panel
    source: AnchorSource
    rotation: FloatArray  # 3 x 3, frame vectors to ICRS unit vectors
    fit_px: float  # RMS of the fit on the crop, in panel pixels
    rays: FloatArray  # frame vectors of the samples
    sky: FloatArray  # their solved ICRS directions


def anchor_candidate(
    panel: int,
    camera: PanelCamera,
    geometry: PanelGeometry,
    source: AnchorSource,
    window: Region,
    *,
    offset: tuple[int, int] = (0, 0),
) -> AnchorCandidate:
    """Fit the frame rotation that reproduces a solve on a window of the panel.

    ``camera`` is the panel in its frame. ``geometry`` maps the pixels of the
    solved image, which starts at ``offset`` in the panel (a crop solve).
    """
    xs = np.linspace(window.x, window.x + window.width - 1, _GRID)
    ys = np.linspace(window.y, window.y + window.height - 1, _GRID)
    x, y = (axis.ravel() for axis in np.meshgrid(xs, ys))
    rays, valid = camera.pixels_to_vectors(x, y)
    sky = geometry.forward(x - offset[0], y - offset[1]).cartesian.xyz
    vectors = np.asarray(getattr(sky, "value", sky), dtype=np.float64).reshape(3, -1).T
    valid &= np.isfinite(vectors).all(axis=1)
    fit = fit_rotation(rays[valid], vectors[valid])
    return AnchorCandidate(
        panel,
        source,
        fit.matrix,
        fit.rms_rad * camera.intrinsics.focal_px,
        rays[valid],
        vectors[valid],
    )


def rotation_angle_deg(first: FloatArray, second: FloatArray) -> float:
    return float(degrees(Rotation.from_matrix(first @ second.T).magnitude()))


@dataclass(frozen=True, slots=True)
class AnchorCheck:
    """Outcome of one anchor candidate; persisted with the alignment solution."""

    panel: int
    source: AnchorSource
    accepted: bool
    fit_px: float
    offset_deg: float | None = None  # from the accepted frame orientation
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class FrameAnchoring:
    rotation: FloatArray | None  # frame to ICRS, or None when the frame stays unanchored
    checks: tuple[AnchorCheck, ...]

    @property
    def accepted(self) -> tuple[int, ...]:
        return tuple(check.panel for check in self.checks if check.accepted)


def anchor_frame(candidates: Sequence[AnchorCandidate]) -> FrameAnchoring:
    """Run the correctness and consistency checks and fix the frame from the majority."""
    fitting = [c for c in candidates if c.fit_px <= fit_limit_px(c.source)]
    rejected = [
        AnchorCheck(
            c.panel,
            c.source,
            False,
            c.fit_px,
            reason=f"The solve fits the lens model at {c.fit_px:.1f} px RMS on the crop.",
        )
        for c in candidates
        if c.fit_px > fit_limit_px(c.source)
    ]
    if not fitting:
        return FrameAnchoring(None, tuple(rejected))
    agree = np.array(
        [
            [rotation_angle_deg(a.rotation, b.rotation) <= AGREEMENT_DEG for b in fitting]
            for a in fitting
        ]
    )
    sizes = agree.sum(axis=1)
    order = sorted(range(len(fitting)), key=lambda i: (-sizes[i], fitting[i].fit_px))
    best = order[0]
    members = np.flatnonzero(agree[best])
    # Another group of the same size outside the best one leaves no majority.
    rivals = [i for i in range(len(fitting)) if not agree[best, i] and sizes[i] == sizes[best]]
    if rivals:
        reason = "The solves disagree and no majority orientation exists."
        checks = [AnchorCheck(c.panel, c.source, False, c.fit_px, reason=reason) for c in fitting]
        return FrameAnchoring(None, tuple(checks + rejected))
    group = [fitting[i] for i in members]
    rotation = fit_rotation(
        np.concatenate([c.rays for c in group]), np.concatenate([c.sky for c in group])
    ).matrix
    checks = []
    for index, candidate in enumerate(fitting):
        offset = rotation_angle_deg(candidate.rotation, rotation)
        if index in members:
            checks.append(
                AnchorCheck(candidate.panel, candidate.source, True, candidate.fit_px, offset)
            )
        else:
            checks.append(
                AnchorCheck(
                    candidate.panel,
                    candidate.source,
                    False,
                    candidate.fit_px,
                    offset,
                    f"The solve disagrees with {len(group)} other anchor(s) by {offset:.2f} degrees.",
                )
            )
    return FrameAnchoring(rotation, tuple(checks + rejected))
