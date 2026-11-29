"""Persisted alignment solution: lens groups, panel rotations and placement status.

The solution is the R3 manifest section described in the
[reorientation plan, Section 5.5](../../../docs/core_base_update.md#55-output-projection-and-persistence).
Each star-linked component is one *frame*: its panels share a lens and their
rotations take camera rays into the frame. Without catalog anchors the frame is
the reference panel's camera frame and the component is *unanchored*; panels
without an accepted link are *unplaced*. Large match lists are not stored here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import TYPE_CHECKING, Any, Literal, cast

import numpy as np
from scipy.spatial.transform import Rotation

from astromosaic.geometry.camera import LENS_PROJECTIONS, LensIntrinsics, PanelCamera

if TYPE_CHECKING:
    # The bundle adjustment imports SciPy's optimizer, which loading a project does not need.
    from astromosaic.alignment.bundle import AdjustedComponent, LensTerm

SOLUTION_FORMAT = 1
type FrameStatus = Literal["unanchored"]
type PanelStatus = Literal["unanchored", "unplaced"]
_FRAME_STATUSES = ("unanchored",)
_PANEL_STATUSES = ("unanchored", "unplaced")
_LENS_TERMS = ("focal", "k1", "k2", "cx", "cy")


def _finite(value: float | None) -> bool:
    return value is None or (isfinite(value) and value >= 0)


@dataclass(frozen=True, slots=True)
class SolvedFrame:
    """One adjusted component: its shared lens and residual summary."""

    reference: int  # zero-based project panel that fixes the relative frame
    status: FrameStatus
    lens: LensIntrinsics
    fitted_terms: tuple[LensTerm, ...]
    matches: int
    kept: int
    p50_px: float | None
    p95_px: float | None

    def __post_init__(self) -> None:
        if self.status not in _FRAME_STATUSES or self.reference < 0:
            raise ValueError("Invalid alignment frame.")
        if any(term not in _LENS_TERMS for term in self.fitted_terms):
            raise ValueError("Unknown fitted lens term.")
        if not (0 <= self.kept <= self.matches) or not (
            _finite(self.p50_px) and _finite(self.p95_px)
        ):
            raise ValueError("Invalid alignment frame residuals.")


@dataclass(frozen=True, slots=True)
class PanelPlacement:
    """Placement of one project panel; the rotation takes its camera rays into its frame."""

    status: PanelStatus
    frame: int | None = None
    rotation_vector: tuple[float, float, float] | None = None
    p50_px: float | None = None
    p95_px: float | None = None

    def __post_init__(self) -> None:
        if self.status not in _PANEL_STATUSES:
            raise ValueError("Unknown panel placement status.")
        placed = self.status != "unplaced"
        if placed != (self.frame is not None) or placed != (self.rotation_vector is not None):
            raise ValueError("A placed panel needs a frame and a rotation; others neither.")
        if self.frame is not None and self.frame < 0:
            raise ValueError("Invalid alignment frame number.")
        vector = self.rotation_vector
        if vector is not None and (len(vector) != 3 or not all(isfinite(v) for v in vector)):
            raise ValueError("The rotation vector must have three finite values.")
        if not (_finite(self.p50_px) and _finite(self.p95_px)):
            raise ValueError("Invalid panel residuals.")


@dataclass(frozen=True, slots=True)
class AlignmentSolution:
    """Alignment of every project panel, bound to the panel sources it was computed from."""

    sources_key: str
    frames: tuple[SolvedFrame, ...]
    panels: tuple[PanelPlacement, ...]
    application_version: str

    def __post_init__(self) -> None:
        key = self.sources_key
        if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("Invalid alignment source fingerprint.")
        for panel in self.panels:
            if panel.frame is not None and panel.frame >= len(self.frames):
                raise ValueError("A panel refers to a missing alignment frame.")
        for number, frame in enumerate(self.frames):
            if frame.reference >= len(self.panels) or self.panels[frame.reference].frame != number:
                raise ValueError("A frame reference panel must belong to that frame.")

    def camera(self, index: int) -> PanelCamera | None:
        """The panel's camera in its frame, or None when it is unplaced."""
        placement = self.panels[index]
        if placement.frame is None or placement.rotation_vector is None:
            return None
        return PanelCamera(self.frames[placement.frame].lens, placement.rotation_vector)

    def frame_panels(self, frame: int) -> tuple[int, ...]:
        return tuple(i for i, panel in enumerate(self.panels) if panel.frame == frame)

    def render_cameras(self, frame: int) -> dict[int, PanelCamera]:
        """Cameras of one frame in a level display frame.

        The reference panel's camera frame has an arbitrary tilt and roll. For
        rendering, the pole points along the panels' mean image "up" direction,
        so latitude behaves like altitude, and longitude zero lies at the mean
        viewing direction. Lines toward the pole stay vertical in the output.
        """
        cameras = {index: self.camera(index) for index in self.frame_panels(frame)}
        placed = {index: camera for index, camera in cameras.items() if camera is not None}
        matrices = np.stack([camera.matrix for camera in placed.values()])
        view = matrices[:, :, 2].sum(axis=0)
        up = -matrices[:, :, 1].sum(axis=0)
        pole = up / np.linalg.norm(up)
        ahead = view - np.dot(view, pole) * pole
        if np.linalg.norm(ahead) < 1e-9:  # every panel looks along the pole
            ahead = np.cross(pole, matrices[0, :, 0])
        ahead /= np.linalg.norm(ahead)
        level = np.stack((ahead, np.cross(pole, ahead), pole))
        result = {}
        for index, camera in placed.items():
            vector = Rotation.from_matrix(level @ camera.matrix).as_rotvec()
            result[index] = PanelCamera(
                camera.intrinsics, (float(vector[0]), float(vector[1]), float(vector[2]))
            )
        return result

    def largest_frame(self, panels: Sequence[int]) -> int | None:
        """The frame that places most of the given panels; ties keep the lower number."""
        counts = [
            sum(self.panels[i].frame == number for i in panels)
            for number in range(len(self.frames))
        ]
        if not counts or max(counts) == 0:
            return None
        return counts.index(max(counts))

    def to_json(self) -> dict[str, object]:
        def number(value: float | None) -> float | None:
            return None if value is None else float(value)

        return {
            "format": SOLUTION_FORMAT,
            "application_version": self.application_version,
            "sources_key": self.sources_key,
            "frames": [
                {
                    "reference": frame.reference,
                    "status": frame.status,
                    "lens": {
                        "width": frame.lens.width,
                        "height": frame.lens.height,
                        "projection": frame.lens.projection,
                        "focal_px": frame.lens.focal_px,
                        "k1": frame.lens.k1,
                        "k2": frame.lens.k2,
                        "k3": frame.lens.k3,
                        "cx": frame.lens.cx,
                        "cy": frame.lens.cy,
                    },
                    "fitted_terms": list(frame.fitted_terms),
                    "matches": frame.matches,
                    "kept": frame.kept,
                    "p50_px": number(frame.p50_px),
                    "p95_px": number(frame.p95_px),
                }
                for frame in self.frames
            ],
            "panels": [
                {
                    "status": panel.status,
                    "frame": panel.frame,
                    "rotation_vector": (
                        None if panel.rotation_vector is None else list(panel.rotation_vector)
                    ),
                    "p50_px": number(panel.p50_px),
                    "p95_px": number(panel.p95_px),
                }
                for panel in self.panels
            ],
        }

    @classmethod
    def from_json(cls, value: object, panel_count: int) -> AlignmentSolution:
        data = _object(value)
        if data["format"] != SOLUTION_FORMAT:
            raise ValueError("Unsupported alignment solution format.")
        version = data["application_version"]
        if not isinstance(version, str) or not version:
            raise ValueError("Invalid alignment application version.")
        if not isinstance(data["frames"], list) or not isinstance(data["panels"], list):
            raise ValueError("Expected alignment frame and panel lists.")
        if len(data["panels"]) != panel_count:
            raise ValueError("The alignment solution does not cover every panel.")
        frames = tuple(_decode_frame(item) for item in data["frames"])
        panels = tuple(_decode_placement(item) for item in data["panels"])
        key = data["sources_key"]
        if not isinstance(key, str):
            raise ValueError("Invalid alignment source fingerprint.")
        return cls(key, frames, panels, version)


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    return cast(dict[str, Any], value)


def _integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer.")
    return value


def _real(value: object) -> float:
    if not isinstance(value, int | float) or isinstance(value, bool) or not isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def _optional_real(value: object) -> float | None:
    return None if value is None else _real(value)


def _decode_frame(value: object) -> SolvedFrame:
    data = _object(value)
    lens = _object(data["lens"])
    projection = lens["projection"]
    if projection not in LENS_PROJECTIONS:
        raise ValueError("Unknown lens projection.")
    terms = data["fitted_terms"]
    if not isinstance(terms, list) or any(term not in _LENS_TERMS for term in terms):
        raise ValueError("Invalid fitted lens terms.")
    intrinsics = LensIntrinsics(
        _integer(lens["width"]),
        _integer(lens["height"]),
        _real(lens["focal_px"]),
        projection,
        _real(lens["k1"]),
        _real(lens["k2"]),
        _real(lens["k3"]),
        _real(lens["cx"]),
        _real(lens["cy"]),
    )
    return SolvedFrame(
        _integer(data["reference"]),
        data["status"],
        intrinsics,
        tuple(terms),
        _integer(data["matches"]),
        _integer(data["kept"]),
        _optional_real(data["p50_px"]),
        _optional_real(data["p95_px"]),
    )


def _decode_placement(value: object) -> PanelPlacement:
    data = _object(value)
    frame = data["frame"]
    vector = data["rotation_vector"]
    if vector is not None and (not isinstance(vector, list) or len(vector) != 3):
        raise ValueError("Invalid panel rotation vector.")
    return PanelPlacement(
        data["status"],
        None if frame is None else _integer(frame),
        None if vector is None else (_real(vector[0]), _real(vector[1]), _real(vector[2])),
        _optional_real(data["p50_px"]),
        _optional_real(data["p95_px"]),
    )


def solution_from_adjustment(
    panel_count: int,
    components: Sequence[AdjustedComponent],
    sources_key: str,
    application_version: str,
) -> AlignmentSolution:
    """Place the panels of every adjusted component; all others are unplaced."""

    def finite(value: float) -> float | None:
        return float(value) if np.isfinite(value) else None

    frames: list[SolvedFrame] = []
    placements: dict[int, PanelPlacement] = {}
    for number, component in enumerate(components):
        frames.append(
            SolvedFrame(
                component.reference,
                "unanchored",
                component.lens,
                component.lens_terms,
                component.matches,
                component.kept,
                finite(component.p50_px),
                finite(component.p95_px),
            )
        )
        residuals: Mapping[int, tuple[float, float]] = component.panel_residuals()
        for panel in component.panels:
            if panel in placements or not 0 <= panel < panel_count:
                raise ValueError("Each panel can belong to one component only.")
            vector = Rotation.from_matrix(component.poses[panel]).as_rotvec()
            p50, p95 = residuals.get(panel, (float("nan"), float("nan")))
            placements[panel] = PanelPlacement(
                "unanchored",
                number,
                (float(vector[0]), float(vector[1]), float(vector[2])),
                finite(p50),
                finite(p95),
            )
    panels = tuple(
        placements.get(index, PanelPlacement("unplaced")) for index in range(panel_count)
    )
    return AlignmentSolution(sources_key, tuple(frames), panels, application_version)
