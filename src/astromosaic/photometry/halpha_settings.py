"""Settings and filename/filter detection for H-alpha panels."""

import re
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

_HALPHA_PATTERN = re.compile(r"(?<![A-Za-z])(?:h[-_ ]?alpha|ha)(?![A-Za-z])", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class HalphaSettings:
    """Parameters controlling how H-alpha panels blend into the color sky."""

    strength: int = 50
    threshold: float = 1.0
    star_light: int = 0

    def __post_init__(self) -> None:
        if (
            isinstance(self.strength, bool)
            or not isinstance(self.strength, int)
            or not 0 <= self.strength <= 100
        ):
            raise ValueError("H-alpha strength must be an integer between 0 and 100.")
        if (
            isinstance(self.threshold, bool)
            or not isinstance(self.threshold, int | float)
            or not isfinite(self.threshold)
            or not 0.0 <= self.threshold <= 5.0
            or round(self.threshold * 2.0) != self.threshold * 2.0
        ):
            raise ValueError("H-alpha threshold must be between 0 and 5 in steps of 0.5.")
        if (
            isinstance(self.star_light, bool)
            or not isinstance(self.star_light, int)
            or not -100 <= self.star_light <= 100
        ):
            raise ValueError("H-alpha star light must be an integer between -100 and 100.")


def suggests_halpha(file_name: str, filter_name: str | None) -> bool:
    """Return True when the filter name or a whole word of the file stem means H-alpha."""
    if filter_name is not None and _HALPHA_PATTERN.search(filter_name) is not None:
        return True
    return _HALPHA_PATTERN.search(Path(file_name).stem) is not None
