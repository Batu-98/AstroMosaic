"""Colors and labels of the Sky + Ground panel roles and mask states, one source for the UI."""

from astromosaic.core.masks import MaskStatus, PanelRole
from astromosaic.pipeline.mask_preview import GROUND_TINT, HATCH, SKY_TINT

ROLE_COLORS: dict[PanelRole, str] = {
    "sky": SKY_TINT,
    "sky-ground": "#D99A2B",
    "ground": GROUND_TINT,
}
REVIEW_COLOR = HATCH
ROLE_LABELS: dict[PanelRole, str] = {
    "sky": "Sky",
    "sky-ground": "Sky + Ground",
    "ground": "Ground",
}
MASK_LABELS: dict[MaskStatus, str] = {
    "auto": "Auto",
    "review": "Review",
    "edited": "Edited",
    "missing": "Missing",
}
