"""Colors and labels of the Sky + Ground panel roles and mask states, one source for the UI."""

from astromosaic.core.masks import MaskStatus, PanelRole

ROLE_COLORS: dict[PanelRole, str] = {
    "sky": "#3D7DD8",
    "sky-ground": "#D99A2B",
    "ground": "#4E9F5A",
}
REVIEW_COLOR = "#D0453A"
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
