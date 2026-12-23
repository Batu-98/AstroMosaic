"""The saved white balance of camera RAW panels."""

from dataclasses import dataclass
from math import isclose, isfinite


@dataclass(frozen=True, slots=True)
class RawWhiteBalance:
    """As-shot multipliers of one panel, used for every panel of the same camera model."""

    multipliers: tuple[float, float, float]  # red, green, blue; the smallest is 1
    camera: str  # model the values belong to
    panel: str  # file name they came from, shown to the user

    def __post_init__(self) -> None:
        if (
            len(self.multipliers) != 3
            or not all(isfinite(value) and value > 0 for value in self.multipliers)
            or not isclose(min(self.multipliers), 1.0, rel_tol=1e-6)
        ):
            raise ValueError("Invalid camera RAW white balance multipliers.")
        if not self.camera or not self.panel:
            raise ValueError("A camera RAW white balance names its camera and panel.")
