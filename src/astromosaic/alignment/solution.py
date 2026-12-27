"""Persisted alignment solution: lens groups, panel rotations and placement status.

The solution is the R3 manifest section described in the
[reorientation plan, Section 5.5](../../../docs/core_base_update.md#55-output-projection-and-persistence).
Each star-linked component is one *frame*: its panels share a lens and their
rotations take camera rays into the frame, which is the reference panel's camera
frame. Accepted catalog anchors give the frame's rotation to the sky; the frame
is then *anchored*, its anchor panels are *anchored* and the others *linked*.
Without anchors the component is *unanchored*. Panels without an accepted link
are *unplaced*. Large match lists are not stored here.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
from math import isfinite
from typing import TYPE_CHECKING, Any, Literal, cast

import numpy as np
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import ANCHOR_SOURCES, AnchorCheck, FrameAnchoring
from astromosaic.alignment.turns import turned_camera
from astromosaic.geometry.camera import LENS_PROJECTIONS, LensIntrinsics, PanelCamera

if TYPE_CHECKING:
    # The bundle adjustment imports SciPy's optimizer, which loading a project does not need.
    from astromosaic.alignment.bundle import AdjustedComponent, LensTerm

# 2 adds the frame's sky rotation and anchor checks; 3 adds catalog match summaries;
# 4 adds the panels' quarter turns and is written only when a panel has one.
SOLUTION_FORMAT = 4
_FORMAT_WITHOUT_TURNS = 3
type FrameStatus = Literal["anchored", "unanchored"]
type PanelStatus = Literal["anchored", "linked", "unanchored", "unplaced"]
_FRAME_STATUSES = ("anchored", "unanchored")
_PANEL_STATUSES = ("anchored", "linked", "unanchored", "unplaced")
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
    # Rotation from the frame to ICRS; present exactly when the frame is anchored.
    sky_rotation: tuple[float, float, float] | None = None
    anchors: tuple[AnchorCheck, ...] = ()
    # Catalog matches of the adjustment: all, kept, and residuals of the kept ones.
    catalog_matches: int = 0
    catalog_kept: int = 0
    catalog_p50_px: float | None = None
    catalog_p95_px: float | None = None

    def __post_init__(self) -> None:
        if self.status not in _FRAME_STATUSES or self.reference < 0:
            raise ValueError("Invalid alignment frame.")
        if not (0 <= self.catalog_kept <= self.catalog_matches) or not (
            _finite(self.catalog_p50_px) and _finite(self.catalog_p95_px)
        ):
            raise ValueError("Invalid catalog match summary.")
        if self.catalog_matches and self.status != "anchored":
            raise ValueError("Only an anchored frame has catalog matches.")
        vector = self.sky_rotation
        if (self.status == "anchored") != (vector is not None) or (
            vector is not None and (len(vector) != 3 or not all(isfinite(v) for v in vector))
        ):
            raise ValueError("An anchored frame needs a sky rotation; others none.")
        if self.status == "anchored" and not any(check.accepted for check in self.anchors):
            raise ValueError("An anchored frame needs an accepted anchor.")
        if any(term not in _LENS_TERMS for term in self.fitted_terms):
            raise ValueError("Unknown fitted lens term.")
        if not (0 <= self.kept <= self.matches) or not (
            _finite(self.p50_px) and _finite(self.p95_px)
        ):
            raise ValueError("Invalid alignment frame residuals.")


@dataclass(frozen=True, slots=True)
class PanelPlacement:
    """Placement of one project panel; the rotation takes its camera rays into its frame.

    The rotation and the frame's lens describe the panel's file after ``turns`` quarter turns.
    """

    status: PanelStatus
    frame: int | None = None
    rotation_vector: tuple[float, float, float] | None = None
    p50_px: float | None = None
    p95_px: float | None = None
    catalog_kept: int = 0  # kept catalog matches of the panel
    catalog_p95_px: float | None = None
    turns: int = 0  # counterclockwise, from the file to the orientation of the lens group

    def __post_init__(self) -> None:
        if self.status not in _PANEL_STATUSES:
            raise ValueError("Unknown panel placement status.")
        if self.turns not in (0, 1, 2, 3) or (self.turns and self.status == "unplaced"):
            raise ValueError("Invalid panel turn.")
        if self.catalog_kept < 0 or not _finite(self.catalog_p95_px):
            raise ValueError("Invalid panel catalog summary.")
        if self.catalog_kept and self.status not in ("anchored", "linked"):
            raise ValueError("Only a panel of an anchored frame has catalog matches.")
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
            anchored = frame.status == "anchored"
            for member in self.frame_panels(number):
                if (self.panels[member].status in ("anchored", "linked")) != anchored:
                    raise ValueError("Panel and frame anchor statuses disagree.")

    def with_anchoring(self, frame: int, anchoring: FrameAnchoring) -> AlignmentSolution:
        """The solution with one frame anchored, or left unanchored, by checked solves."""
        vector = None
        if anchoring.rotation is not None:
            values = Rotation.from_matrix(anchoring.rotation).as_rotvec()
            vector = (float(values[0]), float(values[1]), float(values[2]))
        frames = list(self.frames)
        frames[frame] = replace(
            frames[frame],
            status="unanchored" if vector is None else "anchored",
            sky_rotation=vector,
            anchors=anchoring.checks,
            catalog_matches=0,
            catalog_kept=0,
            catalog_p50_px=None,
            catalog_p95_px=None,
        )
        accepted = set(anchoring.accepted)
        panels = list(self.panels)
        for index in self.frame_panels(frame):
            status: PanelStatus = (
                "unanchored" if vector is None else "anchored" if index in accepted else "linked"
            )
            panels[index] = replace(
                panels[index], status=status, catalog_kept=0, catalog_p95_px=None
            )
        return AlignmentSolution(
            self.sources_key, tuple(frames), tuple(panels), self.application_version
        )

    def with_sky_panels(
        self,
        frame: int,
        poses: Mapping[int, np.ndarray],
        checks: Sequence[AnchorCheck],
        turns: Mapping[int, int] | None = None,
    ) -> AlignmentSolution:
        """The solution with unplaced panels added to an anchored frame.

        ``poses`` take each panel's camera rays into the frame; ``checks`` are the
        accepted solves of the panels themselves, which no star link supports. ``turns``
        are the quarter turns of the panels the poses are given for.
        """
        if self.frames[frame].status != "anchored":
            raise ValueError("Only an anchored frame can take panels placed on the sky.")
        if any(self.panels[index].status != "unplaced" for index in poses):
            raise ValueError("Only unplaced panels can be added to a frame.")
        frames = list(self.frames)
        kept = tuple(check for check in frames[frame].anchors if check.panel not in poses)
        frames[frame] = replace(frames[frame], anchors=(*kept, *checks))
        panels = list(self.panels)
        for index, pose in poses.items():
            panels[index] = PanelPlacement(
                "anchored", frame, _rotation_vector(pose), turns=(turns or {}).get(index, 0)
            )
        return AlignmentSolution(
            self.sources_key, tuple(frames), tuple(panels), self.application_version
        )

    def with_sky_frame(
        self,
        lens: LensIntrinsics,
        rotations: Mapping[int, np.ndarray],
        checks: Sequence[AnchorCheck],
        frame_number: int | None = None,
        turns: Mapping[int, int] | None = None,
    ) -> AlignmentSolution:
        """The solution with an anchored frame of panels solved one by one.

        ``rotations`` take each panel's camera rays to the sky. The first panel is the
        reference. The frame is new, or replaces the unanchored frame ``frame_number``,
        whose panels must all be in ``rotations``; the other panels must be unplaced.
        """
        reference = min(rotations)
        sky = np.asarray(rotations[reference])
        number = len(self.frames) if frame_number is None else frame_number
        if frame_number is not None and (
            self.frames[frame_number].status != "unanchored"
            or not set(self.frame_panels(frame_number)) <= set(rotations)
        ):
            raise ValueError("Only an unanchored frame can be replaced, with all its panels.")
        frame = SolvedFrame(
            reference,
            "anchored",
            lens,
            (),
            0,
            0,
            None,
            None,
            _rotation_vector(sky),
            tuple(checks),
        )
        panels = list(self.panels)
        for index, rotation in rotations.items():
            if panels[index].frame not in (None, frame_number):
                raise ValueError("A panel of another frame cannot join this frame.")
            panels[index] = PanelPlacement(
                "anchored",
                number,
                _rotation_vector(sky.T @ rotation),
                turns=(turns or {}).get(index, 0),
            )
        frames = list(self.frames)
        frames[number : number + 1] = [frame]
        return AlignmentSolution(
            self.sources_key, tuple(frames), tuple(panels), self.application_version
        )

    def with_catalog_adjustment(
        self, frame: int, component: AdjustedComponent, verified: Sequence[int]
    ) -> AlignmentSolution:
        """The solution with one anchored frame replaced by its catalog-term adjustment.

        ``verified`` are the panels whose catalog matches passed the chance check;
        they become *anchored* like panels with an accepted plate solve.
        """
        record = self.frames[frame]
        catalog = component.catalog
        if record.status != "anchored" or component.sky_rotation is None or catalog is None:
            raise ValueError("A catalog adjustment needs an anchored frame and catalog terms.")
        if set(component.panels) != set(self.frame_panels(frame)):
            raise ValueError("The adjustment covers other panels than the frame.")

        def finite(value: float) -> float | None:
            return float(value) if np.isfinite(value) else None

        matches, kept, p50, p95 = catalog.summary()
        sky = Rotation.from_matrix(component.sky_rotation).as_rotvec()
        frames = list(self.frames)
        frames[frame] = replace(
            record,
            reference=component.reference,
            lens=component.lens,
            fitted_terms=component.lens_terms,
            matches=component.matches,
            kept=component.kept,
            p50_px=finite(component.p50_px),
            p95_px=finite(component.p95_px),
            sky_rotation=(float(sky[0]), float(sky[1]), float(sky[2])),
            catalog_matches=matches,
            catalog_kept=kept,
            catalog_p50_px=finite(p50),
            catalog_p95_px=finite(p95),
        )
        anchored = {check.panel for check in record.anchors if check.accepted} | set(verified)
        residuals = component.panel_residuals()
        panels = list(self.panels)
        for index in component.panels:
            vector = Rotation.from_matrix(component.poses[index]).as_rotvec()
            panel_p50, panel_p95 = residuals.get(index, (float("nan"), float("nan")))
            _, panel_kept, _, catalog_p95 = catalog.summary(index)
            panels[index] = PanelPlacement(
                "anchored" if index in anchored else "linked",
                frame,
                (float(vector[0]), float(vector[1]), float(vector[2])),
                finite(panel_p50),
                finite(panel_p95),
                panel_kept,
                finite(catalog_p95) if panel_kept else None,
                self.panels[index].turns,
            )
        return AlignmentSolution(
            self.sources_key, tuple(frames), tuple(panels), self.application_version
        )

    def geometry_key(self) -> str:
        """Fingerprint of the lenses and rotations; results derived from them bind to it."""
        geometry = [
            [
                [
                    [lens.width, lens.height, lens.projection],
                    [float(v) for v in (lens.focal_px, lens.k1, lens.k2, lens.k3)],
                    [float(lens.cx), float(lens.cy)],
                    _floats(frame.sky_rotation),
                ]
                for frame in self.frames
                for lens in (frame.lens,)
            ],
            [
                [panel.frame, _floats(panel.rotation_vector), *([panel.turns] * (panel.turns > 0))]
                for panel in self.panels
            ],
        ]
        digest = sha256(b"astromosaic-alignment-geometry-v1\n")
        digest.update(json.dumps(geometry).encode())
        return digest.hexdigest()

    def camera(self, index: int) -> PanelCamera | None:
        """The camera of the pixels of the panel's file in its frame, or None when unplaced."""
        camera = self.group_camera(index)
        return None if camera is None else turned_camera(camera, self.panels[index].turns)

    def group_camera(self, index: int) -> PanelCamera | None:
        """The panel's camera in the orientation of its lens group, as its star list is."""
        placement = self.panels[index]
        if placement.frame is None or placement.rotation_vector is None:
            return None
        return PanelCamera(self.frames[placement.frame].lens, placement.rotation_vector)

    def frame_panels(self, frame: int) -> tuple[int, ...]:
        return tuple(i for i, panel in enumerate(self.panels) if panel.frame == frame)

    def render_cameras(self, frame: int) -> dict[int, PanelCamera]:
        """Cameras of one frame on the sky, or in a level display frame.

        An anchored frame maps to ICRS through its sky rotation. An unanchored
        frame is the reference panel's camera frame with an arbitrary tilt and
        roll. For rendering, its pole points along the panels' mean image "up"
        direction, so latitude behaves like altitude, and longitude zero lies at
        the mean viewing direction. Lines toward the pole stay vertical.
        """
        cameras = {index: self.camera(index) for index in self.frame_panels(frame)}
        placed = {index: camera for index, camera in cameras.items() if camera is not None}
        sky = self.frames[frame].sky_rotation
        if sky is not None:
            return _rotated(placed, Rotation.from_rotvec(sky).as_matrix())
        matrices = np.stack([camera.matrix for camera in placed.values()])
        view = matrices[:, :, 2].sum(axis=0)
        up = -matrices[:, :, 1].sum(axis=0)
        pole = up / np.linalg.norm(up)
        ahead = view - np.dot(view, pole) * pole
        if np.linalg.norm(ahead) < 1e-9:  # every panel looks along the pole
            ahead = np.cross(pole, matrices[0, :, 0])
        ahead /= np.linalg.norm(ahead)
        return _rotated(placed, np.stack((ahead, np.cross(pole, ahead), pole)))

    def largest_frame(self, panels: Sequence[int]) -> int | None:
        """The frame that places most of the given panels; ties keep the lower number."""
        counts = [
            sum(self.panels[i].frame == number for i in panels)
            for number in range(len(self.frames))
        ]
        if not counts or max(counts) == 0:
            return None
        return counts.index(max(counts))

    @property
    def has_turns(self) -> bool:
        return any(panel.turns for panel in self.panels)

    def to_json(self) -> dict[str, object]:
        def number(value: float | None) -> float | None:
            return None if value is None else float(value)

        return {
            "format": SOLUTION_FORMAT if self.has_turns else _FORMAT_WITHOUT_TURNS,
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
                    "sky_rotation_vector": (
                        None if frame.sky_rotation is None else list(frame.sky_rotation)
                    ),
                    "anchors": [
                        {
                            "panel": check.panel,
                            "source": check.source,
                            "accepted": check.accepted,
                            "fit_px": float(check.fit_px),
                            "offset_deg": number(check.offset_deg),
                            "reason": check.reason,
                        }
                        for check in frame.anchors
                    ],
                    "catalog": {
                        "matches": frame.catalog_matches,
                        "kept": frame.catalog_kept,
                        "p50_px": number(frame.catalog_p50_px),
                        "p95_px": number(frame.catalog_p95_px),
                    },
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
                    "catalog_kept": panel.catalog_kept,
                    "catalog_p95_px": number(panel.catalog_p95_px),
                    **({"turns": panel.turns} if panel.turns else {}),
                }
                for panel in self.panels
            ],
        }

    @classmethod
    def from_json(cls, value: object, panel_count: int) -> AlignmentSolution:
        data = _object(value)
        if data["format"] not in (1, 2, _FORMAT_WITHOUT_TURNS, SOLUTION_FORMAT):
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


def _rotation_vector(matrix: np.ndarray) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _floats(vector: tuple[float, float, float] | None) -> list[float] | None:
    return None if vector is None else [float(value) for value in vector]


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


def _rotated(cameras: Mapping[int, PanelCamera], matrix: np.ndarray) -> dict[int, PanelCamera]:
    """The cameras after one common rotation of their frame."""
    result = {}
    for index, camera in cameras.items():
        vector = Rotation.from_matrix(matrix @ camera.matrix).as_rotvec()
        result[index] = PanelCamera(
            camera.intrinsics, (float(vector[0]), float(vector[1]), float(vector[2]))
        )
    return result


def _vector(value: object) -> tuple[float, float, float] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("Invalid rotation vector.")
    return _real(value[0]), _real(value[1]), _real(value[2])


def _decode_anchor(value: object) -> AnchorCheck:
    data = _object(value)
    reason = data["reason"]
    if data["source"] not in ANCHOR_SOURCES or not isinstance(data["accepted"], bool):
        raise ValueError("Invalid anchor check.")
    if reason is not None and not isinstance(reason, str):
        raise ValueError("Invalid anchor check reason.")
    return AnchorCheck(
        _integer(data["panel"]),
        data["source"],
        data["accepted"],
        _real(data["fit_px"]),
        _optional_real(data["offset_deg"]),
        reason,
    )


def _decode_frame(value: object) -> SolvedFrame:
    data = _object(value)
    anchors = data.get("anchors", [])
    if not isinstance(anchors, list):
        raise ValueError("Expected a list of anchor checks.")
    catalog = _object(data.get("catalog", {}))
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
        _vector(data.get("sky_rotation_vector")),
        tuple(_decode_anchor(item) for item in anchors),
        _integer(catalog.get("matches", 0)),
        _integer(catalog.get("kept", 0)),
        _optional_real(catalog.get("p50_px")),
        _optional_real(catalog.get("p95_px")),
    )


def _decode_placement(value: object) -> PanelPlacement:
    data = _object(value)
    frame = data["frame"]
    return PanelPlacement(
        data["status"],
        None if frame is None else _integer(frame),
        _vector(data["rotation_vector"]),
        _optional_real(data["p50_px"]),
        _optional_real(data["p95_px"]),
        _integer(data.get("catalog_kept", 0)),
        _optional_real(data.get("catalog_p95_px")),
        _integer(data.get("turns", 0)),
    )


def solution_from_adjustment(
    panel_count: int,
    components: Sequence[AdjustedComponent],
    sources_key: str,
    application_version: str,
    turns: Mapping[int, int] | None = None,
) -> AlignmentSolution:
    """Place the panels of every adjusted component; all others are unplaced.

    ``turns`` are the quarter turns of the panels the poses are given for.
    """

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
                turns=(turns or {}).get(panel, 0),
            )
    panels = tuple(
        placements.get(index, PanelPlacement("unplaced")) for index in range(panel_count)
    )
    return AlignmentSolution(sources_key, tuple(frames), panels, application_version)
