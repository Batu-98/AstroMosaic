"""Output formats and the encoding choices of a photo export."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from astromosaic.io import TIFF_SUFFIXES, XISF_SUFFIX

type OutputFormatName = Literal["TIFF", "FITS", "XISF", "PNG", "JPEG"]

FITS_SUFFIXES = {".fits", ".fit", ".fts"}
PNG_SUFFIX = ".png"
JPEG_SUFFIXES = {".jpg", ".jpeg"}
JPEG_MAX_SIDE = 65_500  # libjpeg's JPEG_MAX_DIMENSION
DEFAULT_QUALITY = 95
MIN_SIZE_PERCENT = 5

# The bit depths of a photo in each format; 32 bits are floating point.
PHOTO_DEPTHS: dict[OutputFormatName, tuple[int, ...]] = {
    "TIFF": (8, 16, 32),
    "PNG": (8, 16),
    "JPEG": (8,),
    "FITS": (16, 32),
}
DEFAULT_DEPTH: dict[OutputFormatName, int] = {"TIFF": 16, "PNG": 16, "JPEG": 8, "FITS": 32}
ALPHA_FORMATS: frozenset[OutputFormatName] = frozenset(("TIFF", "PNG"))


@dataclass(frozen=True, slots=True)
class PhotoEncoding:
    """How one photo file stores its samples."""

    format_name: OutputFormatName
    bit_depth: int
    alpha: bool
    quality: int | None = None


@dataclass(frozen=True, slots=True)
class PhotoOptions:
    """Choices for a photo file; None takes the default of its format."""

    bit_depth: int | None = None
    alpha: bool | None = None
    quality: int | None = None
    # Of the picture, not of its file: the side length in percent of the grid, and whether
    # every output pixel averages the source pixels under it.
    size_percent: int = 100
    smooth: bool = False

    def __post_init__(self) -> None:
        if not MIN_SIZE_PERCENT <= self.size_percent <= 100:
            raise ValueError(f"Expected a photo size between {MIN_SIZE_PERCENT} and 100 percent.")

    def resolve(self, format_name: OutputFormatName) -> PhotoEncoding:
        depths = PHOTO_DEPTHS.get(format_name)
        if depths is None:
            raise ValueError(f"Photo exports do not support {format_name}.")
        depth = DEFAULT_DEPTH[format_name] if self.bit_depth is None else self.bit_depth
        if depth not in depths:
            choices = " or ".join(str(value) for value in depths)
            raise ValueError(f"A {format_name} photo stores {choices} bits, not {depth}.")
        has_alpha = format_name in ALPHA_FORMATS
        if self.alpha and not has_alpha:
            raise ValueError(f"A {format_name} photo has no alpha channel.")
        if format_name != "JPEG":
            if self.quality is not None:
                raise ValueError("Only a JPEG photo has a quality setting.")
            return PhotoEncoding(format_name, depth, has_alpha and self.alpha is not False)
        quality = DEFAULT_QUALITY if self.quality is None else self.quality
        if not 1 <= quality <= 100:
            raise ValueError("Expected a JPEG quality between 1 and 100.")
        return PhotoEncoding(format_name, depth, False, quality)


DEFAULT_PHOTO = PhotoOptions()


def reduced_side(length: int, percent: int) -> int:
    """``length`` output pixels at ``percent`` of the size; at least one."""
    return max(1, length * percent // 100)


def photo_format(path: Path) -> OutputFormatName:
    """The photo format that the suffix of ``path`` selects."""
    suffix = path.suffix.lower()
    if suffix in TIFF_SUFFIXES:
        return "TIFF"
    if suffix == PNG_SUFFIX:
        return "PNG"
    if suffix in JPEG_SUFFIXES:
        return "JPEG"
    if suffix in FITS_SUFFIXES:
        return "FITS"
    raise ValueError(
        "Photo mosaic output requires a .tif, .tiff, .png, .jpg, .jpeg, .fits, .fit or .fts "
        "destination."
    )


def scientific_format(path: Path) -> OutputFormatName:
    """The scientific format that the suffix of ``path`` selects."""
    suffix = path.suffix.lower()
    if suffix in TIFF_SUFFIXES:
        return "TIFF"
    if suffix == XISF_SUFFIX:
        return "XISF"
    if suffix in FITS_SUFFIXES:
        return "FITS"
    if suffix == PNG_SUFFIX or suffix in JPEG_SUFFIXES:
        raise ValueError("PNG and JPEG hold photos only; export a photo for them.")
    raise ValueError("The FITS output path must end in .fits, .fit, or .fts.")
