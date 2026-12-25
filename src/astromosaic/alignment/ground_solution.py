"""Persisted ground stitch solution: ground groups and panel rotations.

The solution is the S2 manifest section of the Sky + Ground workflow. Ground
panels are linked by features of the ground itself, so their rotations take each
panel's camera rays into the frame of its *group*, not into the sky. Panels
without an accepted link are *unplaced*. Held-out residuals are the matches
that the group fit did not use. Large match lists are not stored here.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal, cast

# 1 is the first format of the ground solution.
GROUND_SOLUTION_FORMAT = 1
type GroundStatus = Literal["placed", "unplaced"]
_STATUSES = ("placed", "unplaced")


def _finite(value: float | None) -> bool:
    return value is None or (isfinite(value) and value >= 0)


@dataclass(frozen=True, slots=True)
class GroundPlacement:
    """Placement of one project panel; the rotation takes its camera rays into its group.

    ``matches`` counts the accepted inlier correspondences of the panel's links, held-out ones
    included, so it can exceed the number of matches the bundle fit used.
    """

    status: GroundStatus
    group: int | None = None
    rotation_vector: tuple[float, float, float] | None = None
    matches: int = 0
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.status not in _STATUSES:
            raise ValueError("Unknown ground placement status.")
        if self.matches < 0:
            raise ValueError("Invalid ground match count.")
        placed = self.status == "placed"
        if placed != (self.group is not None) or placed != (self.rotation_vector is not None):
            raise ValueError("A placed ground panel needs a group and a rotation; others neither.")
        if self.group is not None and self.group < 0:
            raise ValueError("Invalid ground group number.")
        vector = self.rotation_vector
        if vector is not None and (len(vector) != 3 or not all(isfinite(v) for v in vector)):
            raise ValueError("The rotation vector must have three finite values.")
        if not placed and not self.reason:
            raise ValueError("An unplaced ground panel needs a reason.")
        if placed and self.reason is not None:
            raise ValueError("A placed ground panel has no reason.")


@dataclass(frozen=True, slots=True)
class GroundLinkStat:
    """Summary of the matches between two panels and their held-out residuals."""

    left: int
    right: int
    inliers: int
    held_out: int
    held_out_p50_px: float | None = None
    held_out_p95_px: float | None = None

    def __post_init__(self) -> None:
        if self.left < 0 or self.right < 0 or self.left == self.right:
            raise ValueError("Invalid ground link panels.")
        if self.inliers < 0 or self.held_out < 0:
            raise ValueError("Invalid ground link counts.")
        if not (_finite(self.held_out_p50_px) and _finite(self.held_out_p95_px)):
            raise ValueError("Invalid ground link residuals.")


@dataclass(frozen=True, slots=True)
class GroundSolution:
    """Ground stitch of every project panel, bound to the panel sources and masks used."""

    sources_key: str
    panels: tuple[GroundPlacement, ...]
    links: tuple[GroundLinkStat, ...]
    held_out_p95_px: float | None
    application_version: str
    # Geometry key of the sky alignment that gave the lens and the candidate pairs. None
    # when it was not recorded; such a solution is not checked against the alignment.
    alignment_key: str | None = None

    def __post_init__(self) -> None:
        for key in (self.sources_key, self.alignment_key):
            if key is not None and (
                len(key) != 64 or any(c not in "0123456789abcdef" for c in key)
            ):
                raise ValueError("Invalid ground source fingerprint.")
        if not _finite(self.held_out_p95_px):
            raise ValueError("Invalid ground residuals.")
        if not self.application_version:
            raise ValueError("Invalid ground application version.")
        for link in self.links:
            if max(link.left, link.right) >= len(self.panels):
                raise ValueError("A ground link refers to a missing panel.")

    def to_json(self) -> dict[str, object]:
        def number(value: float | None) -> float | None:
            return None if value is None else float(value)

        return {
            "format": GROUND_SOLUTION_FORMAT,
            "application_version": self.application_version,
            "sources_key": self.sources_key,
            **({"alignment_key": self.alignment_key} if self.alignment_key is not None else {}),
            "held_out_p95_px": number(self.held_out_p95_px),
            "panels": [
                {
                    "status": panel.status,
                    "group": panel.group,
                    "rotation_vector": (
                        None if panel.rotation_vector is None else list(panel.rotation_vector)
                    ),
                    "matches": panel.matches,
                    "reason": panel.reason,
                }
                for panel in self.panels
            ],
            "links": [
                {
                    "left": link.left,
                    "right": link.right,
                    "inliers": link.inliers,
                    "held_out": link.held_out,
                    "held_out_p50_px": number(link.held_out_p50_px),
                    "held_out_p95_px": number(link.held_out_p95_px),
                }
                for link in self.links
            ],
        }

    @classmethod
    def from_json(cls, value: object, panel_count: int) -> GroundSolution:
        data = _object(value)
        if data["format"] != GROUND_SOLUTION_FORMAT:
            raise ValueError("Unsupported ground solution format.")
        version = data["application_version"]
        if not isinstance(version, str) or not version:
            raise ValueError("Invalid ground application version.")
        if not isinstance(data["panels"], list) or not isinstance(data["links"], list):
            raise ValueError("Expected ground panel and link lists.")
        if len(data["panels"]) != panel_count:
            raise ValueError("The ground solution does not cover every panel.")
        key = data["sources_key"]
        if not isinstance(key, str):
            raise ValueError("Invalid ground source fingerprint.")
        alignment_key = data.get("alignment_key")
        if alignment_key is not None and not isinstance(alignment_key, str):
            raise ValueError("Invalid ground alignment fingerprint.")
        return cls(
            key,
            tuple(_decode_placement(item) for item in data["panels"]),
            tuple(_decode_link(item) for item in data["links"]),
            _optional_number(data["held_out_p95_px"]),
            version,
            alignment_key,
        )


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    return cast(dict[str, Any], value)


def _integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer.")
    return value


def _optional_number(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ValueError("Expected a number.")
    return float(value)


def _number(value: object) -> float:
    number = _optional_number(value)
    if number is None:
        raise ValueError("Expected a number.")
    return number


def _decode_placement(value: object) -> GroundPlacement:
    data = _object(value)
    status, vector, reason = data["status"], data["rotation_vector"], data["reason"]
    if not isinstance(status, str) or not (reason is None or isinstance(reason, str)):
        raise ValueError("Invalid ground placement.")
    group = data["group"]
    rotation: tuple[float, float, float] | None = None
    if vector is not None:
        if not isinstance(vector, list) or len(vector) != 3:
            raise ValueError("The rotation vector must have three values.")
        rotation = (
            _number(vector[0]),
            _number(vector[1]),
            _number(vector[2]),
        )
    return GroundPlacement(
        cast(GroundStatus, status),
        None if group is None else _integer(group),
        rotation,
        _integer(data["matches"]),
        reason,
    )


def _decode_link(value: object) -> GroundLinkStat:
    data = _object(value)
    return GroundLinkStat(
        _integer(data["left"]),
        _integer(data["right"]),
        _integer(data["inliers"]),
        _integer(data["held_out"]),
        _optional_number(data["held_out_p50_px"]),
        _optional_number(data["held_out_p95_px"]),
    )
